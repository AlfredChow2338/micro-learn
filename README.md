# Micro-learn

Turn uploaded notes (`.pdf`, `.txt`, `.png`) into Duolingo-style 60-second revision exercises: multiple choice, fill-in-the-blank, and short concept cards.

The iOS client is a thin SwiftUI renderer. Extraction, generation, grading, and scheduling live in FastAPI.

## Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Health check: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)  
OpenAPI: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

PNG extraction uses local Tesseract OCR. On Debian/Ubuntu: `sudo apt-get install tesseract-ocr`.

Optional LLM generation uses any OpenAI-compatible API. Never commit a real key.

```bash
export LLM_API_KEY=...
export LLM_BASE_URL=https://api.openai.com/v1
export LLM_MODEL=gpt-4o-mini
```

DeepSeek:

```bash
export LLM_API_KEY=...
export LLM_BASE_URL=https://api.deepseek.com/v1
export LLM_MODEL=deepseek-chat
```

If `LLM_API_KEY` is unset, a deterministic local generator is used.

User auth uses Sign in with Apple, Google OAuth, and a guest fallback. Set `AUTH_JWT_SECRET` in production. Apple and Google audience checks use `APPLE_CLIENT_ID` and `GOOGLE_CLIENT_ID`. The iOS Google browser flow also needs `GOOGLE_CLIENT_SECRET` and, optionally, `GOOGLE_REDIRECT_URI`. A signed-in guest can upgrade to Apple or Google and keep their decks, sessions, and weaknesses. Persistence uses SQLite by default, or Postgres when `DATABASE_URL` is set. See `backend/README.md`.

Generation traces are written as JSONL to `backend/traces/generation_traces.jsonl` (`TRACE_LOG_PATH` overrides the path).

### Tests and verification

```bash
cd backend
source .venv/bin/activate
pytest
python -m evals.run_evals
```

The full local loop (ruff, strict mypy, pytest, offline evals) is:

```bash
./scripts/verify.sh
# or
make verify
```

Backend E2E journeys live under `backend/tests/e2e/`. They cover health/cold start, guest and Apple/Google account linking, `.pdf` / `.txt` / `.png` uploads, the 60-second quiz loop, weakness scheduling, error states, and a mocked LLM generator.

Real Postgres E2E tests run when `TEST_POSTGRES_URL` or `DATABASE_URL` is set. CI starts a Postgres 16 service and exports `TEST_POSTGRES_URL`. Locally:

```bash
export TEST_POSTGRES_URL='postgresql://postgres:postgres@127.0.0.1:5432/microlearn_e2e'
./scripts/verify.sh
```

Those tests create a fresh database, check schema initialization and idempotent restart, then verify guest-to-Apple and guest-to-Google linking for new and existing accounts.

Live evals, when a key is available:

```bash
cd backend
python -m evals.run_evals --live
```

## iOS

Requires Xcode 15+ and [XcodeGen](https://github.com/yonaskolb/XcodeGen).

```bash
cd ios
xcodegen generate
open MicroLearn.xcodeproj
```

Run the `MicroLearn` scheme on an iOS 17+ simulator. Debug and Release builds talk to `https://micro-learn-l9pa.onrender.com` by default. Override the URL from the Home settings gear when you want a local API.

XCUITest E2E coverage lives in `ios/MicroLearnUITests`. The suite launches with `-UITesting` and a `-UITestScenario` value so the app stubs API responses and does not call the live backend or an LLM. Run it on macOS with Xcode 15+:

```bash
./scripts/ios-ui-tests.sh
# or
make ios-ui-tests
```

Equivalent manual command after `xcodegen generate`:

```bash
cd ios
xcodebuild test \
  -project MicroLearn.xcodeproj \
  -scheme MicroLearn \
  -destination 'platform=iOS Simulator,name=iPhone 16' \
  -only-testing:MicroLearnUITests \
  CODE_SIGNING_ALLOWED=NO
```

The app opens on Home with a local 6-card Starter Deck, so a first session can start immediately. Home shows a habit header with streak, daily goal, and due cards from `GET /v1/stats`. After a round, **Next 60s round** starts another session so momentum never dead-ends. After the second completed session (or the first real-deck session), guests can opt into a local daily reminder. A guest session is created in the background. After the first completed round, guests can save progress with Apple or Google. Session tokens and the last signed-in user are stored in the Keychain. Sign in with Apple needs the `com.apple.developer.applesignin` entitlement from `ios/MicroLearn/MicroLearn.entitlements`. Google uses `ASWebAuthenticationSession` and the `microlearn://` URL scheme. Account deletion is in the Home settings sheet.

## Deploy for Free (Render / Cloudflare Tunnel) & TestFlight

1. **Deploy the API.** On [Render](https://render.com), create a free Web Service from this repo (`render.yaml` uses `backend/Dockerfile`, health check `/health`). Set `LLM_API_KEY` and, for persistent storage, `DATABASE_URL` (Supabase IPv4 pooler) in the Render dashboard; do not commit them. For a local HTTPS URL instead, run `cloudflared tunnel --url http://127.0.0.1:8000`.
2. **Point the app at the API.** Debug and Release builds use `https://micro-learn-l9pa.onrender.com` from `ios/project.yml` / `Info.plist`. TestFlight builds can also override the URL in-app with the Home settings gear.
3. **Upload to TestFlight.** In Xcode, add the 1024×1024 icon to `AppIcon`, archive the Release scheme, and upload an Internal Testing build. `ITSAppUsesNonExemptEncryption` is already `false`.
