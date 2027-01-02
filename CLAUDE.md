# Datiemo

A private web app for event invites, replies, seat picking and door check-in.
Next.js in `web/`, FastAPI in `api/`, PostgreSQL 16, all run with Docker Compose.
It runs on Cloud Run and Cloud SQL from M1.

`PLAN.md` is the source of truth. If this file and `PLAN.md` disagree, follow
`PLAN.md` and tell the owner.

## Before any work

- Find the current milestone: the first one in `PLAN.md` section 8 with an
  unticked box.
- Read the rules (section 1.4), that milestone, its routes (section 7.3), its
  tests (section 9.2), and the other sections it names. Do not read the whole
  plan. Find sections with `grep -n '^#' PLAN.md`.
- Tell the owner your plan for the next checkbox, and wait for "go".

## While working

- One checkbox at a time. Build nothing from a later milestone.
- Write the tests named in the milestone first.
- Never weaken, skip or delete a test to make it pass.
- Use the versions in section 4.6. Ask before adding any other package.
- If a rule is missing, unclear or looks wrong, stop and ask. Do not guess.
- Do not change the rules or the SQL in `PLAN.md` unless the owner says so.

## Main session and subagents

- M0, M1, M2, M6 and M10: no subagents. Other milestones: follow section 14.
- Only the main session commits, ticks boxes and runs `./scripts/verify.sh`.
- If you are a subagent, your task is already approved, so do not wait for "go".
  Edit only the files you own, and report back to the main session.

## Commands (these work once M0 is built)

- Start: `docker compose up --build`
- API tests: `docker compose exec api pytest tests/unit tests/integration`
- One API test file: `docker compose exec api pytest tests/unit/test_layout.py`
- Update API types: `./scripts/gen-api-types.sh`
- Check everything: `./scripts/verify.sh`

## Finishing a checkbox

- Run the checks and show the real output. If something fails or was not run,
  say so.
- Commit on a branch for the milestone, never straight to `main`. Then tick the
  box in `PLAN.md`.
- At the end of a milestone, give the owner the demo steps. The owner decides
  when it is done.

## Never

- Commit `.env`, or print, log or ask for a secret. The owner fills in `.env`.
- Delete data, or remove Docker volumes, without asking.
- Use real guest names or emails in tests, sample data or staging.
- Release to production, or change Google Cloud, without a clear yes from the
  owner. From Gate 1 on, real guests are using it (rule R18).