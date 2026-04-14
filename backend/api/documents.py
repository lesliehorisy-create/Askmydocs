from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import get_current_user
from backend.error import api_error
from backend.middleware.rate_limit import enforce_rate_limit
from backend.models import Document, KnowledgeBase, User
from backend.schemas import DocumentResponse
from backend.services.rag_service import RagService
from backend.tasks.document_task import process_document
from backend.tasks.queue import document_queue

router = APIRouter(
    prefix="/api/kb/{kb_id}/documents",
    tags=["documents"],
    dependencies=[Depends(enforce_rate_limit)],
)

ALLOWED_EXTENSIONS = {".pdf", ".md", ".txt"}


def _get_owned_kb(db: Session, user_id: int, kb_id: int) -> KnowledgeBase:
    stmt = select(KnowledgeBase).where(KnowledgeBase.id == kb_id, KnowledgeBase.user_id == user_id)
    kb = db.execute(stmt).scalar_one_or_none()
    if not kb:
        raise api_error(status.HTTP_404_NOT_FOUND, "kb_not_found", "Knowledge base not found")
    return kb


@router.post("", response_model=DocumentResponse)
def upload_document(
    kb_id: int,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    _get_owned_kb(db, user.id, kb_id)

    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise api_error(status.HTTP_400_BAD_REQUEST, "doc_invalid_format", "Unsupported file format")

    from backend.config import get_settings

    settings = get_settings()
    base_dir = Path(settings.files_dir)
    base_dir.mkdir(parents=True, exist_ok=True)

    stored_name = f"{uuid.uuid4().hex}{suffix}"
    full_path = base_dir / stored_name
    with full_path.open("wb") as fp:
        shutil.copyfileobj(file.file, fp)

    doc = Document(
        kb_id=kb_id,
        user_id=user.id,
        filename=file.filename or stored_name,
        file_path=str(full_path),
        status="pending",
        chunk_count=0,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    try:
        document_queue.enqueue(process_document, doc.id)
    except Exception:
        process_document(doc.id)

    return DocumentResponse(
        id=doc.id,
        filename=doc.filename,
        status=doc.status,
        chunk_count=doc.chunk_count,
        created_at=doc.created_at,
        error_msg=doc.error_msg,
    )


@router.get("", response_model=list[DocumentResponse])
def list_documents(
    kb_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentResponse]:
    _get_owned_kb(db, user.id, kb_id)
    stmt = select(Document).where(Document.kb_id == kb_id).order_by(Document.created_at.desc())
    rows = db.execute(stmt).scalars().all()
    return [
        DocumentResponse(
            id=row.id,
            filename=row.filename,
            status=row.status,
            chunk_count=row.chunk_count,
            created_at=row.created_at,
            error_msg=row.error_msg,
        )
        for row in rows
    ]


@router.get("/{doc_id}", response_model=DocumentResponse)
def get_document(
    kb_id: int,
    doc_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    _get_owned_kb(db, user.id, kb_id)
    stmt = select(Document).where(Document.id == doc_id, Document.kb_id == kb_id)
    doc = db.execute(stmt).scalar_one_or_none()
    if not doc:
        raise api_error(status.HTTP_404_NOT_FOUND, "doc_not_found", "Document not found")

    return DocumentResponse(
        id=doc.id,
        filename=doc.filename,
        status=doc.status,
        chunk_count=doc.chunk_count,
        created_at=doc.created_at,
        error_msg=doc.error_msg,
    )


@router.delete("/{doc_id}")
def delete_document(
    kb_id: int,
    doc_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    _get_owned_kb(db, user.id, kb_id)
    stmt = select(Document).where(Document.id == doc_id, Document.kb_id == kb_id)
    doc = db.execute(stmt).scalar_one_or_none()
    if not doc:
        raise api_error(status.HTTP_404_NOT_FOUND, "doc_not_found", "Document not found")

    try:
        Path(doc.file_path).unlink(missing_ok=True)
    except Exception:
        pass

    RagService().delete_document_chunks(kb_id, doc.id)

    db.delete(doc)
    db.commit()
    return {"message": "Document deleted"}
