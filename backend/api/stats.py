from fastapi import APIRouter, Depends, status
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import get_current_user
from backend.error import api_error
from backend.middleware.rate_limit import enforce_rate_limit
from backend.models import Feedback, KnowledgeBase, Message, RetrievalLog, Session as ChatSession, User
from backend.schemas import FeedbackRequest, KBStatsResponse

router = APIRouter(tags=["stats"], dependencies=[Depends(enforce_rate_limit)])


def _ensure_kb_owner(db: Session, kb_id: int, user_id: int) -> KnowledgeBase:
    kb = db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id, KnowledgeBase.user_id == user_id)).scalar_one_or_none()
    if not kb:
        raise api_error(status.HTTP_404_NOT_FOUND, "kb_not_found", "Knowledge base not found")
    return kb


@router.post("/api/messages/{message_id}/feedback")
def submit_feedback(
    message_id: int,
    payload: FeedbackRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    message = db.execute(select(Message).where(Message.id == message_id)).scalar_one_or_none()
    if not message or message.role != "assistant":
        raise api_error(status.HTTP_404_NOT_FOUND, "message_not_found", "Assistant message not found")

    session_obj = db.execute(select(ChatSession).where(ChatSession.id == message.session_id)).scalar_one_or_none()
    if not session_obj or session_obj.user_id != user.id:
        raise api_error(status.HTTP_403_FORBIDDEN, "forbidden", "No permission")

    feedback = Feedback(message_id=message.id, user_id=user.id, rating=payload.rating)
    db.add(feedback)
    db.commit()
    return {"message": "Feedback saved"}


@router.get("/api/kb/{kb_id}/stats", response_model=KBStatsResponse)
def kb_stats(
    kb_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> KBStatsResponse:
    _ensure_kb_owner(db, kb_id, user.id)

    session_ids_subq = select(ChatSession.id).where(ChatSession.kb_id == kb_id, ChatSession.user_id == user.id)

    total_messages = db.execute(
        select(func.count(Message.id)).where(and_(Message.session_id.in_(session_ids_subq), Message.role == "assistant"))
    ).scalar()

    feedback_count = db.execute(
        select(func.count(Feedback.id)).join(Message, Message.id == Feedback.message_id).where(Message.session_id.in_(session_ids_subq))
    ).scalar()

    positive_count = db.execute(
        select(func.count(Feedback.id))
        .join(Message, Message.id == Feedback.message_id)
        .where(and_(Message.session_id.in_(session_ids_subq), Feedback.rating == 1))
    ).scalar()

    avg_resp = db.execute(
        select(func.avg(Message.response_time_ms)).where(
            and_(Message.session_id.in_(session_ids_subq), Message.role == "assistant", Message.response_time_ms.is_not(None))
        )
    ).scalar()

    positive_rate = (positive_count / feedback_count) if feedback_count else 0.0

    return KBStatsResponse(
        kb_id=kb_id,
        total_messages=int(total_messages or 0),
        feedback_count=int(feedback_count or 0),
        positive_feedback_rate=float(positive_rate),
        avg_response_time_ms=float(avg_resp or 0.0),
    )


@router.get("/api/messages/{message_id}/sources")
def message_sources(
    message_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    message = db.execute(select(Message).where(Message.id == message_id)).scalar_one_or_none()
    if not message:
        raise api_error(status.HTTP_404_NOT_FOUND, "message_not_found", "Message not found")

    session_obj = db.execute(select(ChatSession).where(ChatSession.id == message.session_id)).scalar_one_or_none()
    if not session_obj or session_obj.user_id != user.id:
        raise api_error(status.HTTP_403_FORBIDDEN, "forbidden", "No permission")

    logs = db.execute(
        select(RetrievalLog).where(RetrievalLog.message_id == message_id).order_by(RetrievalLog.score.asc())
    ).scalars().all()

    return [
        {
            "id": log.id,
            "document_id": log.document_id,
            "chunk_index": log.chunk_index,
            "chunk_text": log.chunk_text,
            "score": log.score,
            "created_at": log.created_at,
        }
        for log in logs
    ]
