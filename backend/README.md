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

All `/v1/decks`, `/v1/materials`, `/v1/sessions`, and `/v1/weaknesses` routes require `Authorization: Bearer <access_token>`. `GET /health` stays public.

## Tests

```bash
cd backend
source .venv/bin/activate
ruff check app evals tests
mypy app evals tests
pytest
python -m evals.run_evals
```
