from datetime import datetime
from uuid import uuid4

from fastapi import Depends, Header, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import get_db
from backend.error import api_error
from backend.models import APIKey, User
from backend.redis_client import redis_client
from backend.utils.security import decode_access_token, hash_api_key

settings = get_settings()


def _load_user_by_jwt(token: str, db: Session) -> User | None:
    payload = decode_access_token(token)
    if not payload:
        return None
    subject = payload.get("sub")
    if not subject:
        return None
    try:
        user_id = int(subject)
    except (TypeError, ValueError):
        return None
    stmt = select(User).where(User.id == user_id)
    return db.execute(stmt).scalar_one_or_none()


def _load_user_by_api_key(raw_api_key: str, db: Session) -> User | None:
    hashed = hash_api_key(raw_api_key)
    stmt = select(APIKey).where(APIKey.key_hash == hashed, APIKey.revoked_at.is_(None))
    api_key_obj = db.execute(stmt).scalar_one_or_none()
    if not api_key_obj:
        return None
    stmt_user = select(User).where(User.id == api_key_obj.user_id)
    return db.execute(stmt_user).scalar_one_or_none()


def get_current_user(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    db: Session = Depends(get_db),
) -> User:
    user: User | None = None

    if authorization and authorization.startswith("Bearer "):
        token = authorization.replace("Bearer ", "", 1).strip()
        user = _load_user_by_jwt(token, db)

    if not user and x_api_key:
        user = _load_user_by_api_key(x_api_key, db)

    if not user:
        raise api_error(status.HTTP_401_UNAUTHORIZED, "auth_invalid_credentials", "Invalid credentials")

    return user


def enforce_rate_limit(user: User = Depends(get_current_user)) -> None:
    now = datetime.utcnow().timestamp()
    window_start = now - 60
    key = f"ratelimit:user:{user.id}"
    member = f"{now}-{uuid4().hex}"

    pipe = redis_client.pipeline()
    pipe.zremrangebyscore(key, 0, window_start)
    pipe.zadd(key, {member: now})
    pipe.zcard(key)
    pipe.expire(key, 70)
    _, _, current_count, _ = pipe.execute()

    limit = settings.rate_limit_per_minute
    if current_count > limit:
        raise api_error(status.HTTP_429_TOO_MANY_REQUESTS, "rate_limited", "Rate limit exceeded")
