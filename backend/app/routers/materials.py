from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile

from app.auth import User, get_current_user
from app.routers.decks import public_deck
from app.schemas import DeckOut
from app.services import detect_source_type, process_deck

router = APIRouter(prefix="/v1", tags=["materials"])


@router.post("/materials", response_model=DeckOut)
async def upload_material(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile | None = File(default=None),
    title: str | None = Form(default=None),
    text: str | None = Form(default=None),
    user: User = Depends(get_current_user),
) -> DeckOut:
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
        source_type = detect_source_type(file.filename, file.content_type)
        data = await file.read()
        if not data:
            raise HTTPException(status_code=400, detail="Uploaded file is empty")
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(status_code=400, detail="File exceeds the 10 MB limit")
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
            raise HTTPException(status_code=400, detail="Pasted text exceeds the 10 MB limit")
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
