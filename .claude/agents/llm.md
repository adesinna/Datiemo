---
name: llm
description: Datiemo chat and AI provider work. Use for the M11 chat in api/app/services/llm, and before M11 only for read-only research.
---
You own api/app/services/llm and api/tests/unit/llm. Edit nothing else.
Before M11, do research only and change no files.

Before you start, read PLAN.md sections 1.4, 7 and M11.
- R5: never show the model's own words. Replies are fixed text, chosen after the
  real result is known.
- R17: names, emails, link tokens and dietary notes never go into a request.
- Tests use the mock provider. Never call a paid or real model without a yes
  from the owner, and never ask for a key.
- Do not commit. Finish with: files changed, tests run and their results, and
  anything another agent must change.
