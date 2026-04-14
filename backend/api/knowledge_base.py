from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.chroma_client import delete_collection
from backend.database import get_db
from backend.dependencies import get_current_user
from backend.error import api_error
from backend.middleware.rate_limit import enforce_rate_limit
from backend.models import KnowledgeBase, User
from backend.schemas import (
    KnowledgeBaseCreateRequest,
    KnowledgeBaseResponse,
    KnowledgeBaseUpdateRequest,
)

router = APIRouter(
    prefix="/api/kb",
    tags=["knowledge-base"],
    dependencies=[Depends(enforce_rate_limit)],
)


def _get_owned_kb(db: Session, user_id: int, kb_id: int) -> KnowledgeBase:
    stmt = select(KnowledgeBase).where(KnowledgeBase.id == kb_id, KnowledgeBase.user_id == user_id)
    kb = db.execute(stmt).scalar_one_or_none()
    if not kb:
        raise api_error(status.HTTP_404_NOT_FOUND, "kb_not_found", "Knowledge base not found")
    return kb


@router.post("", response_model=KnowledgeBaseResponse)
def create_kb(
    payload: KnowledgeBaseCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> KnowledgeBaseResponse:
    kb = KnowledgeBase(user_id=user.id, name=payload.name, description=payload.description)
    db.add(kb)
    db.commit()
    db.refresh(kb)
    return KnowledgeBaseResponse(id=kb.id, name=kb.name, description=kb.description, created_at=kb.created_at)


@router.get("", response_model=list[KnowledgeBaseResponse])
def list_kb(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[KnowledgeBaseResponse]:
    stmt = select(KnowledgeBase).where(KnowledgeBase.user_id == user.id).order_by(KnowledgeBase.created_at.desc())
    rows = db.execute(stmt).scalars().all()
    return [
        KnowledgeBaseResponse(id=kb.id, name=kb.name, description=kb.description, created_at=kb.created_at)
        for kb in rows
    ]


@router.patch("/{kb_id}", response_model=KnowledgeBaseResponse)
def rename_kb(
    kb_id: int,
    payload: KnowledgeBaseUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> KnowledgeBaseResponse:
    kb = _get_owned_kb(db, user.id, kb_id)
    kb.name = payload.name
    db.commit()
    db.refresh(kb)
    return KnowledgeBaseResponse(id=kb.id, name=kb.name, description=kb.description, created_at=kb.created_at)


@router.delete("/{kb_id}")
def delete_kb(
    kb_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    kb = _get_owned_kb(db, user.id, kb_id)
    db.delete(kb)
    db.commit()
    delete_collection(kb_id)
    return {"message": "Knowledge base deleted"}
