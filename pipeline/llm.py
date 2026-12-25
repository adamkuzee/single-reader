"""Model calls with a hard daily budget.

Runner `claude-cli` (default): `claude -p --model <m> --output-format json`, prompt on stdin, using the
user's own Claude subscription. Runner `api`: the Anthropic Python SDK with ANTHROPIC_API_KEY.

Every call asks for JSON, validates it, and retries once on a parse failure. Spend is tracked in
me/cache/costs.json per day; a call that would push past budget.usd_per_day raises BudgetExceeded
and the caller falls back to the heuristic path.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from string import Template

from .common import PROMPTS, Ctx, log, read_json, write_json

# $ per million tokens (input, output). Update here if prices change.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00), "claude-opus-5-5": (4.00, 20.00),
          "claude-sonnet-5": (2.00, 10.00), "claude-haiku-4-5": (1.00, 5.00)}
CLI_OVERHEAD_USD = 0.0012  # claude -p makes a small side call per invocation
DEFAULT_MODELS = {"triage": "claude-haiku-5-5", "judge": "claude-sonnet-5-5", "cards": "claude-sonnet-5-5",
                  "topics": "claude-haiku-5-5"}


class BudgetExceeded(RuntimeError):
    pass


class LLMError(RuntimeError):
    pass


def est_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def est_cost(model, tin, tout) -> float:
    pi, po = PRICES.get(model, (2.0, 10.0))
    return (tin * pi + tout * po) / 1e6


def render(name: str, **vars) -> tuple[str, str]:
    """prompts/<name>.md holds a system part, a line '---', then the user part. $vars are substituted."""
    raw = (PROMPTS / f"{name}.md").read_text()
    sys_part, _, user_part = raw.partition("\n---\n")
    return Template(sys_part).safe_substitute(vars).strip(), Template(user_part).safe_substitute(vars).strip()


def extract_json(text: str):
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    for open_, close in (("{", "}"), ("[", "]")):
        i, j = t.find(open_), t.rfind(close)
        if i >= 0 and j > i:
            try:
                return json.loads(t[i:j + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("no JSON in reply")


class Runner:
    def __init__(self, prof: dict, enabled=True):
        b = prof.get("budget") or {}
        self.runner = os.environ.get("DAILY_READS_RUNNER") or b.get("runner", "claude-cli")  # claude-cli | api
        self.cap = float(b.get("usd_per_day", 0.5))
        self.models = {**DEFAULT_MODELS, **(b.get("models") or {})}
        self.enabled = enabled
        self.calls = []
        costs = read_json(Ctx.cache("costs.json"), {}) or {}
        self.spent_before = float(costs.get(Ctx.today.isoformat(), 0.0))
        if enabled and self.runner == "claude-cli" and not shutil.which(os.environ.get("CLAUDE_BIN", "claude")):
            log("claude CLI not found; set budget.runner: api or install Claude Code. Falling back to --no-llm.")
            self.enabled = False
        if enabled and self.runner == "api":
            try:
                import anthropic  # noqa: F401
            except ImportError:
                log("anthropic SDK not installed (pip install anthropic). Falling back to --no-llm.")
                self.enabled = False

    @property
    def spent(self):
        return self.spent_before + sum(c["usd"] for c in self.calls)

    def _record(self, stage, model, usd, tin, tout):
        self.calls.append({"stage": stage, "model": model, "usd": round(usd, 5), "in": tin, "out": tout})
        costs = read_json(Ctx.cache("costs.json"), {}) or {}
        costs[Ctx.today.isoformat()] = round(self.spent, 5)
        write_json(Ctx.cache("costs.json"), costs)

    def json(self, stage: str, prompt: str, vars: dict, max_tokens=4000, validate=None, effort="low"):
        """Render prompts/<prompt>.md, call the model for this stage, return validated JSON."""
        if not self.enabled:
            raise LLMError("LLM disabled")
        model = self.models.get(stage, DEFAULT_MODELS.get(stage, "claude-sonnet-5-5"))
        system, user = render(prompt, **vars)
        worst = est_cost(model, est_tokens(system + user), max_tokens) + (CLI_OVERHEAD_USD if self.runner == "claude-cli" else 0)
        if self.spent + worst > self.cap:
            raise BudgetExceeded(f"{stage}: next call (≤${worst:.3f}) would pass the ${self.cap:.2f}/day budget "
                                 f"(spent ${self.spent:.3f})")
        last_err = None
        for attempt in range(2):
            msg = user if attempt == 0 else user + "\n\nYour previous reply was not valid JSON. Reply with only the JSON object, nothing else."
            text, usd, tin, tout = self._call(model, system, msg, max_tokens, effort)
            self._record(stage, model, usd, tin, tout)
            try:
                data = extract_json(text)
                if validate:
                    data = validate(data)
                return data
            except Exception as ex:
                last_err = ex
                log(f"  {stage}: bad JSON ({str(ex)[:80]}); {'retrying' if attempt == 0 else 'giving up'}")
                if self.spent + worst > self.cap:
                    break
        raise LLMError(f"{stage}: {last_err}")

    def _call(self, model, system, user, max_tokens, effort):
        if self.runner == "api":
            return self._api(model, system, user, max_tokens, effort)
        return self._cli(model, system, user, effort)

    def _cli(self, model, system, user, effort):
        cmd = [os.environ.get("CLAUDE_BIN", "claude"), "-p", "--model", model, "--output-format", "json",
               "--system-prompt", system, "--tools", "", "--no-session-persistence", "--strict-mcp-config",
               "--disable-slash-commands"]
        if effort:
            cmd += ["--effort", effort]
        try:
            p = subprocess.run(cmd, input=user, capture_output=True, text=True, timeout=600, cwd=str(Ctx.me))
        except subprocess.TimeoutExpired:
            raise LLMError("claude -p timed out")
        try:
            out = json.loads(p.stdout)
        except json.JSONDecodeError:
            raise LLMError(f"claude -p: {(p.stderr or p.stdout)[-300:]}")
        if out.get("is_error"):
            raise LLMError(f"claude -p error: {str(out.get('result'))[:300]}")
        u = out.get("usage") or {}
        tin = (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
        tout = u.get("output_tokens") or 0
        usd = out.get("total_cost_usd")
        if usd is None:
            usd = est_cost(model, tin, tout) + CLI_OVERHEAD_USD
        return out.get("result") or "", float(usd), tin, tout

    def _api(self, model, system, user, max_tokens, effort):
        import anthropic
        client = anthropic.Anthropic()
        kw = {"output_config": {"effort": effort}} if effort else {}
        r = client.messages.create(model=model, max_tokens=max_tokens, system=system,
                                   messages=[{"role": "user", "content": user}], **kw)
        if r.stop_reason == "refusal":
            raise LLMError("model declined")
        text = "".join(b.text for b in r.content if b.type == "text")
        tin = r.usage.input_tokens + (r.usage.cache_read_input_tokens or 0) + (r.usage.cache_creation_input_tokens or 0)
        return text, est_cost(model, tin, r.usage.output_tokens), tin, r.usage.output_tokens

    def summary(self) -> str:
        by = {}
        for c in self.calls:
            by.setdefault(c["stage"], [0, 0.0])
            by[c["stage"]][0] += 1
            by[c["stage"]][1] += c["usd"]
        parts = [f"{k} {n}× ${v:.3f}" for k, (n, v) in by.items()]
        return f"model spend this run ${sum(c['usd'] for c in self.calls):.3f} ({', '.join(parts) or 'none'}); today ${self.spent:.3f} of ${self.cap:.2f}"
