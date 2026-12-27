# Micro-learn backend

FastAPI service that extracts uploaded notes, generates 60-second revision cards, and scopes every study record to the signed-in user.

## Run

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Health check: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)

## Auth environment variables

| Variable | Purpose |
| --- | --- |
| `AUTH_JWT_SECRET` | HS256 secret used to mint 30-day app session tokens. If unset, the API logs a warning and uses a development-only fallback. Set a long random value in production. |
| `APPLE_CLIENT_ID` | Apple Services ID or iOS bundle ID (`com.alfredchow.microlearn`). When set, Apple identity tokens must have a matching `aud`. |
| `GOOGLE_CLIENT_ID` | Google OAuth client ID. When set, Google ID tokens must have a matching `aud`. Required for `/v1/auth/google/start`. |
| `GOOGLE_CLIENT_SECRET` | Google OAuth client secret. Required with `GOOGLE_CLIENT_ID` for the browser OAuth flow. |
| `GOOGLE_REDIRECT_URI` | Optional absolute callback URL. Defaults to `{base_url}/v1/auth/google/callback`. Must match the URI registered in Google Cloud. |

Sign in with Apple verifies RS256 identity tokens against `https://appleid.apple.com/auth/keys`. Google verifies ID tokens against `https://www.googleapis.com/oauth2/v3/certs`. The iOS Google button opens `GET /v1/auth/google/start`, which redirects back to `microlearn://auth/callback?token=...`.

Guest fallback: `POST /v1/auth/guest`. Current user: `GET /v1/auth/me`. Account deletion: `DELETE /v1/auth/me`.

When a signed-in guest upgrades to Apple or Google, send the current guest session as `Authorization: Bearer <guest_token>`. `POST /v1/auth/apple` and `POST /v1/auth/google` also accept an optional `guest_token` body field. `GET /v1/auth/google/start` accepts `guest_token` as a query parameter or Bearer header, stores the validated guest user id in the signed OAuth `state`, and migrates decks, sessions, and weaknesses in `GET /v1/auth/google/callback`. Missing, invalid, expired, or non-guest tokens are ignored and normal Apple/Google sign-in continues.

Apple and Google auth responses include `guest_linked` (`bool`) and `linked_decks_count` (`int`). They are `false` and `0` when no guest was linked. The Google OAuth callback redirect carries the same values as `guest_linked` and `linked_decks_count` query parameters next to `token`.

All `/v1/decks`, `/v1/materials`, `/v1/sessions`, `/v1/weaknesses`, `/v1/stats`, and `/v1/events` routes require `Authorization: Bearer <access_token>`. `GET /health` stays public.

`GET /v1/stats` returns timezone-accurate habit stats. Pass `tz_name` (IANA, for example `Asia/Shanghai`) and/or `tz_offset_minutes`. Invalid `tz_name` falls back to the offset, then UTC. The streak counts consecutive local calendar days with at least one completed session, and yesterday still counts so a user who studied yesterday has not lost the streak before today's round.

`POST /v1/events` accepts one analytics event or `{ "events": [ ... ] }`. Core `event_name` values are `session_started`, `session_completed`, `session_abandoned`, `summary_cta_tapped`, `upload_succeeded`, and `upload_failed`. Each event needs a client-generated UUID `event_id`; retries with the same id are ignored.

## Database

If `DATABASE_URL` is unset, the API stores data in local SQLite at `backend/data/microlearn.db`. That keeps local development and pytest zero-config.

Set `DATABASE_URL` to a PostgreSQL URI to persist users, decks, cards, sessions, answers, and weaknesses. The backend uses `psycopg` v3. Non-localhost URLs get `sslmode=require` unless the URI already sets `sslmode`. Connections pass `prepare_threshold=None` so prepared statements are never used.

Render free web services are IPv4-only. Supabase direct database hosts are IPv6, so use an IPv4 pooler URI:

| Mode | Port | When to use |
| --- | --- | --- |
| Transaction pooler | `6543` | Recommended for Render. Compatible with PgBouncer transaction pooling because this API disables prepared statements. |
| Session pooler | `5432` | Use when you want session-level pooler behavior. Also IPv4-compatible. |

Example Transaction pooler URI:

```bash
export DATABASE_URL='postgresql://postgres.[PROJECT-REF]:[PASSWORD]@aws-0-[REGION].pooler.supabase.com:6543/postgres'
```

Example Session pooler URI:

```bash
export DATABASE_URL='postgresql://postgres.[PROJECT-REF]:[PASSWORD]@aws-0-[REGION].pooler.supabase.com:5432/postgres'
```

Copy the pooler host, user, and password from the Supabase dashboard (**Connect** → **Pooler**). Do not commit `DATABASE_URL`. On Render, set it as a secret environment variable (`sync: false` in `render.yaml`).

## Tests

```bash
cd backend
source .venv/bin/activate
ruff check app evals tests
mypy app evals tests
pytest
python -m evals.run_evals
```

End-to-end journeys are in `tests/e2e/`. Real Postgres coverage is skipped unless `TEST_POSTGRES_URL` or `DATABASE_URL` points at a live Postgres instance. CI sets `TEST_POSTGRES_URL` from a Postgres 16 service container.
