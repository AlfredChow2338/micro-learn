from __future__ import annotations

import base64
from pathlib import Path

import httpx
from PIL import Image
from pypdf import PdfReader

from app.config import Settings

MAX_PDF_PAGES = 100
MAX_EXTRACTED_CHARS = 100_000
MAX_IMAGE_PIXELS = 25_000_000

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


class ExtractionError(ValueError):
    pass


def extract_text(path: Path, source_type: str, settings: Settings) -> str:
    if source_type == "txt":
        return _cap_extracted_text(_extract_txt(path))
    if source_type == "pdf":
        return _cap_extracted_text(_extract_pdf(path))
    if source_type == "png":
        return _cap_extracted_text(_extract_png(path, settings))
    raise ExtractionError(f"Unsupported source type: {source_type}")


def extract_pasted_text(text: str) -> str:
    cleaned = text.replace("\x00", "").strip()
    if not cleaned:
        raise ExtractionError("Pasted text is empty")
    return _cap_extracted_text(cleaned)


def _cap_extracted_text(text: str) -> str:
    if len(text) <= MAX_EXTRACTED_CHARS:
        return text
    return text[:MAX_EXTRACTED_CHARS]


def _extract_txt(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ExtractionError("TXT files must be UTF-8 encoded") from exc
    cleaned = text.replace("\x00", "").strip()
    if not cleaned:
        raise ExtractionError("TXT file contained no text")
    return cleaned


def _extract_pdf(path: Path) -> str:
    try:
        reader = PdfReader(str(path))
        page_count = len(reader.pages)
        if page_count > MAX_PDF_PAGES:
            raise ExtractionError("PDF exceeds the 100 page limit")
        pages = [(page.extract_text() or "") for page in reader.pages]
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError("Could not read PDF") from exc
    cleaned = "\n".join(pages).strip()
    if not cleaned:
        raise ExtractionError("PDF contained no extractable text")
    return cleaned


def _assert_png_safe(path: Path) -> None:
    try:
        with Image.open(path) as image:
            image.load()
            width, height = image.size
    except Image.DecompressionBombError as exc:
        raise ExtractionError("Image is too large to process") from exc
    except Exception as exc:
        raise ExtractionError("Could not read the PNG image") from exc
    if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
        raise ExtractionError("Image is too large to process")


def _extract_png(path: Path, settings: Settings) -> str:
    """Vision/OCR hook: LLM vision when configured, otherwise local Tesseract."""
    _assert_png_safe(path)
    if settings.llm_enabled:
        try:
            vision_text = _extract_png_with_vision(path, settings)
            if vision_text.strip():
                return vision_text.strip()
        except Exception:
            # Fall through to local OCR so uploads still work offline.
            pass
    return _extract_png_with_ocr(path)


def _extract_png_with_ocr(path: Path) -> str:
    try:
        import pytesseract
    except ImportError as exc:
        raise ExtractionError("PNG OCR is not available") from exc

    try:
        with Image.open(path) as image:
            rgb = image.convert("RGB")
            text = pytesseract.image_to_string(rgb)
    except pytesseract.TesseractNotFoundError as exc:
        raise ExtractionError("PNG OCR is not available") from exc
    except Image.DecompressionBombError as exc:
        raise ExtractionError("Image is too large to process") from exc
    except Exception as exc:
        raise ExtractionError("Could not read the PNG image") from exc

    cleaned = (text or "").strip()
    if not cleaned:
        raise ExtractionError("PNG contained no extractable text")
    return cleaned


def _extract_png_with_vision(path: Path, settings: Settings) -> str:
    image_b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    payload = {
        "model": settings.llm_model,
        "temperature": 0,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            "Extract all readable study text from this image. "
                            "Return only the plain text, no commentary."
                        ),
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{image_b64}"},
                    },
                ],
            }
        ],
    }
    api_key = settings.llm_api_key or ""
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    url = settings.llm_base_url.rstrip("/") + "/chat/completions"
    with httpx.Client(timeout=45.0) as client:
        response = client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        data = response.json()
    return str(data["choices"][0]["message"]["content"])
