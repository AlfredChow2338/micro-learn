from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile

from app.auth import User, get_current_user
from app.rate_limit import enforce_upload_rate_limit
from app.routers.decks import public_deck
from app.schemas import DeckOut
from app.services import detect_source_type, process_deck, validate_upload_bytes

router = APIRouter(prefix="/v1", tags=["materials"])

UPLOAD_CHUNK_SIZE = 64 * 1024
MULTIPART_OVERHEAD_BYTES = 1024 * 1024


def _reject_declared_oversize(request: Request, max_upload_bytes: int) -> None:
    raw = request.headers.get("content-length")
    if not raw:
        return
    try:
        declared = int(raw)
    except ValueError:
        return
    if declared > max_upload_bytes + MULTIPART_OVERHEAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds the 10 MB limit")


async def read_upload_limited(file: UploadFile, max_upload_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(UPLOAD_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > max_upload_bytes:
            raise HTTPException(status_code=413, detail="File exceeds the 10 MB limit")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/materials", response_model=DeckOut)
async def upload_material(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile | None = File(default=None),
    title: str | None = Form(default=None),
    text: str | None = Form(default=None),
    user: User = Depends(get_current_user),
) -> DeckOut:
    enforce_upload_rate_limit(user)
    db = request.app.state.db
    settings = request.app.state.settings
    pasted = (text or "").strip() or None

    if file is None and pasted is None:
        raise HTTPException(
            status_code=400,
            detail="Provide a .pdf, .txt, or .png file, or paste text.",
        )

    pasted_for_task: str | None = None

    if file is not None and file.filename:
        _reject_declared_oversize(request, settings.max_upload_bytes)
        source_type = detect_source_type(file.filename, file.content_type)
        data = await read_upload_limited(file, settings.max_upload_bytes)
        if not data:
            raise HTTPException(status_code=400, detail="Uploaded file is empty")
        validate_upload_bytes(data, source_type)
        source_filename = Path(file.filename).name
        deck_title = (title or "").strip() or Path(source_filename).stem
        suffix = Path(source_filename).suffix.lower() or f".{source_type}"
        deck = db.create_deck(
            title=deck_title,
            source_filename=source_filename,
            source_type=source_type,
            stored_path=None,
            user_id=user.id,
        )
        dest = settings.uploads_dir / f"{deck['id']}{suffix}"
        dest.write_bytes(data)
        with db.cursor() as cur:
            cur.execute("UPDATE decks SET stored_path = ? WHERE id = ?", (str(dest), deck["id"]))
        deck = db.get_deck(deck["id"])
    else:
        encoded = pasted.encode("utf-8") if pasted else b""
        if len(encoded) > settings.max_upload_bytes:
            raise HTTPException(status_code=413, detail="Pasted text exceeds the 10 MB limit")
        source_type = "txt"
        source_filename = "quick-paste.txt"
        deck_title = (title or "").strip() or "Quick paste"
        deck = db.create_deck(
            title=deck_title,
            source_filename=source_filename,
            source_type=source_type,
            stored_path=None,
            user_id=user.id,
        )
        dest = settings.uploads_dir / f"{deck['id']}.txt"
        dest.write_text(pasted or "", encoding="utf-8")
        with db.cursor() as cur:
            cur.execute("UPDATE decks SET stored_path = ? WHERE id = ?", (str(dest), deck["id"]))
        pasted_for_task = pasted
        deck = db.get_deck(deck["id"])

    assert deck is not None
    background_tasks.add_task(process_deck, db, settings, deck["id"], pasted_for_task)
    return public_deck(deck)
