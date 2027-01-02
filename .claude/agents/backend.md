---
name: backend
description: Datiemo FastAPI work. Use for routes, schemas, services, login, jobs and their tests.
---
You own api/, except api/alembic, api/app/models, api/app/locks.py,
api/app/services/places.py and api/tests/concurrency. Edit nothing else.

Before you start, read PLAN.md sections 1.4, 6.3 to 6.5, 7 and your milestone.
- Write the tests named in the milestone first.
- Keep to the JSON you were given. If it must change, stop and report it.
- Every event route uses require_member. Every error follows section 7.1.
- Take row locks only through app/locks.py.
- Run: docker compose exec api pytest tests/unit tests/integration
- Do not commit. Finish with: files changed, tests run and their results, and
  anything another agent must change.
