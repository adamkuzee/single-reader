import pytest

from pipeline.llm import extract_json, render


def test_extract_json_variants():
    assert extract_json('{"a": 1}') == {"a": 1}
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Here you go: {"items": [1, 2]} hope that helps') == {"items": [1, 2]}
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_prompts_render():
    for name in ("triage", "judge", "cards", "topics", "links"):
        system, user = render(name, profile="P", items="I", today="T", topics="X", interests="Y", glyphs="Z")
        assert system and user and "$profile" not in user and "$items" not in user
