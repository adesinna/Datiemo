# Datiemo

A private web app for event invites, replies, seat picking and door check-in.

Next.js in `web/`, FastAPI in `api/` and PostgreSQL 16, all run with Docker
Compose. `PLAN.md` is the full build plan.

## Start

1. Copy the settings file: `cp .env.example .env`
2. Fill in `POSTGRES_PASSWORD` and `LINK_SECRET` in `.env`. Make each one with:

   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

   Never commit `.env`.
3. Start everything: `docker compose up --build`
4. Open the address in `APP_BASE_URL` (http://localhost:3000 by default).

Emails sent during development appear in Mailpit at http://localhost:8025.

## Test

With the app running:

- Everything: `./scripts/verify.sh`
- API tests only: `docker compose exec api pytest tests/unit tests/integration`
- Browser tests, as an iPhone and an Android phone. Run these in `web/`:

  ```bash
  npm ci
  npx playwright install webkit chromium   # once
  npm run e2e
  ```

`./scripts/check-prod.sh` builds the production images and checks them with a
throwaway database. It does not need the app running.

After changing the API, update the web app's types with
`./scripts/gen-api-types.sh`. GitHub runs all of these on every
pull request.

## Stop and reset

- Stop, and keep the data: `docker compose down`
- Reset: `docker compose down -v`. **This permanently deletes the local
  database.** The next start makes a new, empty one.

The database password is set when the database is first created. Changing
`POSTGRES_PASSWORD` later does not change it.

## Release and roll back

Added in milestone M1.
