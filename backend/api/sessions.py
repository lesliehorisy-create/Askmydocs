from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import get_current_user
from backend.error import api_error
from backend.middleware.rate_limit import enforce_rate_limit
from backend.models import KnowledgeBase, Message, Session as ChatSession, User
from backend.schemas import ChatRequest, ChatResponse, MessageResponse, SessionCreateRequest, SessionResponse
from backend.services.rag_service import RagService

router = APIRouter(tags=["sessions"], dependencies=[Depends(enforce_rate_limit)])


def _get_owned_kb(db: Session, user_id: int, kb_id: int) -> KnowledgeBase:
    stmt = select(KnowledgeBase).where(KnowledgeBase.id == kb_id, KnowledgeBase.user_id == user_id)
    kb = db.execute(stmt).scalar_one_or_none()
    if not kb:
        raise api_error(status.HTTP_404_NOT_FOUND, "kb_not_found", "Knowledge base not found")
    return kb


def _get_owned_session(db: Session, user_id: int, session_id: int) -> ChatSession:
    stmt = select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user_id)
    session_obj = db.execute(stmt).scalar_one_or_none()
    if not session_obj:
        raise api_error(status.HTTP_404_NOT_FOUND, "session_not_found", "Session not found")
    return session_obj


@router.post("/api/kb/{kb_id}/sessions", response_model=SessionResponse)
def create_session(
    kb_id: int,
    payload: SessionCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SessionResponse:
    _get_owned_kb(db, user.id, kb_id)
    now = datetime.utcnow()
    session_obj = ChatSession(user_id=user.id, kb_id=kb_id, title=payload.title, summary=None, created_at=now, updated_at=now)
    db.add(session_obj)
    db.commit()
    db.refresh(session_obj)
    return SessionResponse(
        id=session_obj.id,
        kb_id=session_obj.kb_id,
        title=session_obj.title,
        summary=session_obj.summary,
        created_at=session_obj.created_at,
        updated_at=session_obj.updated_at,
    )


@router.get("/api/kb/{kb_id}/sessions", response_model=list[SessionResponse])
def list_sessions(
    kb_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SessionResponse]:
    _get_owned_kb(db, user.id, kb_id)
    stmt = select(ChatSession).where(ChatSession.kb_id == kb_id, ChatSession.user_id == user.id).order_by(ChatSession.updated_at.desc())
    rows = db.execute(stmt).scalars().all()
    return [
        SessionResponse(
            id=row.id,
            kb_id=row.kb_id,
            title=row.title,
            summary=row.summary,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


@router.get("/api/sessions/{session_id}/messages", response_model=list[MessageResponse])
def list_messages(
    session_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MessageResponse]:
    _get_owned_session(db, user.id, session_id)
    stmt = select(Message).where(Message.session_id == session_id).order_by(Message.created_at.asc())
    rows = db.execute(stmt).scalars().all()
    return [
        MessageResponse(
            id=row.id,
            role=row.role,
            content=row.content,
            sources=row.sources,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.post("/api/sessions/{session_id}/chat")
def chat(
    session_id: int,
    payload: ChatRequest,
    stream: bool = True,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session_obj = _get_owned_session(db, user.id, session_id)
    rag = RagService()

    if stream:
        generator = rag.stream_answer_sse(db, session_obj, payload.question)
        return StreamingResponse(generator, media_type="text/event-stream")

    answer, sources, _, _, _ = rag.answer_question(db, session_obj, payload.question)
    return ChatResponse(answer=answer, sources=sources)


@router.delete("/api/sessions/{session_id}")
def delete_session(
    session_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    session_obj = _get_owned_session(db, user.id, session_id)
    db.delete(session_obj)
    db.commit()
    return {"message": "Session deleted"}
