from pathlib import Path
from uuid import uuid4
from datetime import timedelta
import io

from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Body, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select, desc
from sqlalchemy.orm import Session

from app.config import (
    ASSET_DIR, MAX_PHOTO_MB, CORS_ORIGINS, AUTH_MODE, APP_ENV
)
from app.database import Base, engine, get_db, ensure_schema_compat
from app.auth import get_current_user_id
from app.models import CvDraft, Asset, Preview, ExportedFile, Confirmation, utcnow
from app.cv_schema import new_cv, validate_cv_content
from app.rag_service import search_rag
from app.tool_service import (
    TOOL_DEFS, OPENAI_TOOLS, TOOL_BY_NAME, POLICY, validate_tool_args,
    execute_tool, create_confirmation
)
from app.model_client import ModelClient, get_model_client
from app.orchestrator import (
    chat_turn, resolve_pending_action, list_conversations, get_conversation
)

Base.metadata.create_all(bind=engine)
ensure_schema_compat()

app = FastAPI(
    title="AI CV Studio Backend",
    version="0.1.0",
    description="Backend sécurisé pour le brouillon de CV, les outils de l'agent, les photos et les PDF."
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS if APP_ENV == "production" else ["*"],
    allow_credentials=False,
    allow_methods=["GET","POST","PATCH","OPTIONS"],
    allow_headers=["Authorization","Content-Type"],
)

class ToolExecutionRequest(BaseModel):
    arguments: dict = Field(default_factory=dict)

class ConfirmationRequest(BaseModel):
    tool_name: str
    arguments: dict

class DraftPatchRequest(BaseModel):
    patch: dict

@app.get("/health")
def health():
    return {"status": "ok", "service": "ai-cv-studio-backend", "version": app.version}

@app.get("/v1/tools")
def list_tools(user_id: str = Depends(get_current_user_id)):
    return {"tools": TOOL_DEFS, "openai_tools": OPENAI_TOOLS, "policy": POLICY}

@app.get("/v1/rag/search")
def rag_search(
    q: str = Query(..., min_length=2),
    profession: str | None = None,
    section: str | None = None,
    limit: int = Query(default=5, ge=1, le=20),
    user_id: str = Depends(get_current_user_id),
):
    try:
        results = search_rag(q, profession=profession, section=section, limit=limit)
    except FileNotFoundError:
        raise HTTPException(status_code=503, detail="Index RAG indisponible sur ce serveur.")
    return {"results": results, "count": len(results)}


@app.get("/v1/cv/draft")
def get_draft(user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    row = db.get(CvDraft, user_id)
    if row is None:
        data = new_cv()
        row = CvDraft(user_id=user_id, cv_id=data["cv_id"], content=data, version=1)
        db.add(row)
        db.commit()
        db.refresh(row)
    return {"cv": row.content, "draft_version": row.version, "updated_at": row.updated_at}

@app.patch("/v1/cv/draft")
def patch_draft(
    req: DraftPatchRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    row = db.get(CvDraft, user_id)
    if row is None:
        data = new_cv()
        row = CvDraft(user_id=user_id, cv_id=data["cv_id"], content=data, version=1)
        db.add(row)
        db.commit()
        db.refresh(row)
    allowed = {
        "candidate_facts","target_role","language","professional_summary",
        "skills","education","certifications","languages","experiences","projects",
        "section_order","hidden_sections","section_overrides","template_id"
    }
    unknown = set(req.patch) - allowed
    if unknown:
        raise HTTPException(422, detail=f"Champs non autorisés : {sorted(unknown)}")
    if "template_id" in req.patch and req.patch["template_id"] not in {
        "classique","colonne_titres","barre_gauche","barre_droite","bandeau","chronologie","encadre","lisere"
    }:
        raise HTTPException(422, detail="Modèle inconnu.")
    content = dict(row.content)
    content.update(req.patch)
    content["review_status"] = "needs_candidate_review"
    errors = validate_cv_content(content)
    if errors:
        raise HTTPException(
            status_code=422,
            detail={"message": "CV invalide : corrigez les champs avant sauvegarde.", "errors": errors},
        )
    row.content = content
    row.version += 1
    row.updated_at = utcnow()
    db.add(row)
    db.commit()
    return {"cv": row.content, "draft_version": row.version}

@app.post("/v1/confirmations")
def confirm_tool_action(
    req: ConfirmationRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    return create_confirmation(db, user_id, req.tool_name, req.arguments)

@app.post("/v1/tools/{tool_name}/execute")
def tool_execute(
    tool_name: str,
    req: ToolExecutionRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    return {
        "tool_name": tool_name,
        "result": execute_tool(db, user_id, tool_name, req.arguments)
    }

@app.post("/v1/assets/photo")
async def upload_profile_photo(
    file: UploadFile = File(...),
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    max_bytes = MAX_PHOTO_MB * 1024 * 1024
    raw = await file.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise HTTPException(413, detail=f"Image trop volumineuse (maximum {MAX_PHOTO_MB} Mo).")
    if not raw:
        raise HTTPException(400, detail="Fichier vide.")
    try:
        image = Image.open(io.BytesIO(raw))
        image.verify()
        image = Image.open(io.BytesIO(raw))
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError):
        raise HTTPException(415, detail="Format d'image non pris en charge.")
    if image.width < 64 or image.height < 64:
        raise HTTPException(422, detail="Image trop petite.")
    if image.width * image.height > 25_000_000:
        raise HTTPException(413, detail="Image trop grande en nombre de pixels.")
    image.thumbnail((2000, 2000), Image.Resampling.LANCZOS)
    asset_id = f"asset_{uuid4().hex}"
    path = ASSET_DIR / f"{asset_id}.jpg"
    image.save(path, format="JPEG", quality=90, optimize=True)
    asset = Asset(
        id=asset_id, user_id=user_id, path=str(path),
        mime_type="image/jpeg", kind="profile_photo", is_attached=False
    )
    db.add(asset)
    db.commit()
    return {"asset_id": asset_id, "mime_type": "image/jpeg", "width": image.width, "height": image.height}

@app.get("/v1/assets/{asset_id}")
def get_asset(asset_id: str, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    asset = db.get(Asset, asset_id)
    if not asset or asset.user_id != user_id:
        raise HTTPException(404, detail="Fichier introuvable.")
    return FileResponse(asset.path, media_type=asset.mime_type)

@app.get("/v1/previews/{preview_ref}")
def get_preview(preview_ref: str, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    preview = db.get(Preview, preview_ref)
    if not preview or preview.user_id != user_id or not Path(preview.path).exists():
        raise HTTPException(404, detail="Aperçu introuvable.")
    return FileResponse(preview.path, media_type="application/pdf", filename="cv-preview.pdf")

@app.post("/v1/previews/{preview_ref}/approve-export")
def approve_preview_export(
    preview_ref: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db)
):
    preview = db.get(Preview, preview_ref)
    row = db.get(CvDraft, user_id)
    if not preview or preview.user_id != user_id:
        raise HTTPException(404, detail="Aperçu introuvable.")
    if row is None or row.version != preview.draft_version:
        raise HTTPException(409, detail="Le brouillon a changé depuis cet aperçu.")
    args = {
        "template_id": preview.template_id,
        "preview_ref": preview.id,
        "confirmed_by_user": True
    }
    return create_confirmation(db, user_id, "export_cv_pdf", args)

@app.get("/v1/exports/{export_id}")
def get_export(export_id: str, user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)):
    exported = db.get(ExportedFile, export_id)
    if not exported or exported.user_id != user_id or not Path(exported.path).exists():
        raise HTTPException(404, detail="Export introuvable.")
    return FileResponse(exported.path, media_type="application/pdf", filename="cv-ai-cv-studio.pdf")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None


class ResolvePendingRequest(BaseModel):
    approve: bool


@app.post("/v1/chat")
async def chat(
    req: ChatRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
    model_client: ModelClient = Depends(get_model_client),
):
    return await chat_turn(db, user_id, req.conversation_id, req.message, model_client)


@app.post("/v1/chat/{conversation_id}/pending/{pending_id}/resolve")
async def resolve_pending(
    conversation_id: str,
    pending_id: str,
    req: ResolvePendingRequest,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
    model_client: ModelClient = Depends(get_model_client),
):
    return await resolve_pending_action(
        db, user_id, conversation_id, pending_id, req.approve, model_client
    )


@app.get("/v1/conversations")
def conversations(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    return {"conversations": list_conversations(db, user_id)}


@app.get("/v1/conversations/{conversation_id}")
def conversation_detail(
    conversation_id: str,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    return get_conversation(db, user_id, conversation_id)
