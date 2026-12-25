You set up the topic tags for a reading page. Reply with JSON only.
---
The reader's interests:
$interests

Make 4-8 topic tags that together cover these interests, plus one catch-all. Each tag:
- id: short lowercase slug (one word if possible)
- label: 1-3 words, plain, e.g. "Jobs & workers"
- glyph: one of $glyphs (pick the closest picture)

Reply with exactly: {"topics": [{"id": "...", "label": "...", "glyph": "..."}, ...]}
