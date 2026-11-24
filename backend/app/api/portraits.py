from uuid import uuid4

from fastapi import APIRouter, Query, Request

from app.api.routes import DB
from app.models import Player
from app.repositories.directory import DirectoryRepository
from app.schemas import PlayerOut, PlayerPatch
from app.services.league import DomainError, LeagueService

router = APIRouter(prefix="/api/v1")


@router.post("/players/{player_id}/portrait", response_model=PlayerOut)
async def upload_portrait(player_id: int, request: Request, db: DB, source: str = Query(min_length=1, max_length=300), license: str = Query(min_length=1, max_length=300)):
    formats = {"image/png": (".png", lambda value: value.startswith(b"\x89PNG\r\n\x1a\n")), "image/jpeg": (".jpg", lambda value: value.startswith(b"\xff\xd8\xff")), "image/webp": (".webp", lambda value: value.startswith(b"RIFF") and value[8:12] == b"WEBP")}
    mime = request.headers.get("content-type", "").split(";")[0]
    if mime not in formats:
        raise DomainError("Upload a PNG, JPEG or WebP image", 415)
    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > 5 * 1024 * 1024:
            raise DomainError("Portraits must be at most five megabytes", 413)
    extension, valid_signature = formats[mime]
    if not valid_signature(content):
        raise DomainError("The image content does not match its declared format", 422)
    root = request.app.state.settings.data_dir.resolve()
    portraits = (root / "portraits").resolve()
    if not portraits.is_relative_to(root):
        raise DomainError("Portrait directory resolves outside configured storage")
    portraits.mkdir(parents=True, exist_ok=True)
    filename = uuid4().hex + extension
    path = portraits / filename
    try:
        with path.open("xb") as destination:
            destination.write(content)
        player = LeagueService(db).patch_player(player_id, PlayerPatch(portrait_path=f"/portraits/{filename}", portrait_source=source, portrait_license=license))
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return DirectoryRepository(db).player_out(player)
