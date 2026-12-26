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

PNG extraction uses local Tesseract OCR. On Debian/Ubuntu: `sudo apt-get install tesseract-ocr`. Optional LLM generation:

```bash
export LLM_API_KEY=...
export LLM_BASE_URL=https://api.openai.com/v1
export LLM_MODEL=gpt-4o-mini
```

If `LLM_API_KEY` is unset, a deterministic local generator is used.

### Tests

```bash
cd backend
source .venv/bin/activate
pytest
```

## iOS

Requires Xcode 15+ and [XcodeGen](https://github.com/yonaskolb/XcodeGen).

```bash
cd ios
xcodegen generate
open MicroLearn.xcodeproj
```

Run the `MicroLearn` scheme on an iOS 17+ simulator. The app talks to `http://127.0.0.1:8000` by default.
