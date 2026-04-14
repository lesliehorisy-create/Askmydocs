from datetime import datetime

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import get_current_user
from backend.error import api_error
from backend.middleware.rate_limit import enforce_rate_limit
from backend.models import APIKey, User
from backend.schemas import (
    APIKeyCreateRequest,
    APIKeyCreateResponse,
    APIKeyItem,
    LoginRequest,
    MeResponse,
    RegisterRequest,
    TokenResponse,
)
from backend.utils.security import (
    create_access_token,
    generate_api_key,
    hash_api_key,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    exists_stmt = select(User).where(User.email == payload.email)
    exists = db.execute(exists_stmt).scalar_one_or_none()
    if exists:
        raise api_error(status.HTTP_400_BAD_REQUEST, "auth_email_exists", "Email already registered")

    user = User(email=payload.email, hashed_password=hash_password(payload.password))
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(str(user.id))
    return TokenResponse(access_token=token)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    stmt = select(User).where(User.email == payload.email)
    user = db.execute(stmt).scalar_one_or_none()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise api_error(status.HTTP_401_UNAUTHORIZED, "auth_invalid_credentials", "Invalid email or password")

    token = create_access_token(str(user.id))
    return TokenResponse(access_token=token)


@router.get("/me", response_model=MeResponse)
def me(
    user: User = Depends(get_current_user),
    _: None = Depends(enforce_rate_limit),
) -> MeResponse:
    return MeResponse(id=user.id, email=user.email, created_at=user.created_at)


@router.post("/api-keys", response_model=APIKeyCreateResponse)
def create_api_key(
    payload: APIKeyCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _: None = Depends(enforce_rate_limit),
) -> APIKeyCreateResponse:
    raw_key = generate_api_key()
    key_obj = APIKey(user_id=user.id, name=payload.name, key_hash=hash_api_key(raw_key))
    db.add(key_obj)
    db.commit()
    db.refresh(key_obj)

    return APIKeyCreateResponse(
        id=key_obj.id,
        name=key_obj.name,
        key=raw_key,
        created_at=key_obj.created_at,
    )


@router.get("/api-keys", response_model=list[APIKeyItem])
def list_api_keys(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _: None = Depends(enforce_rate_limit),
) -> list[APIKeyItem]:
    stmt = select(APIKey).where(APIKey.user_id == user.id).order_by(APIKey.created_at.desc())
    rows = db.execute(stmt).scalars().all()
    return [
        APIKeyItem(id=row.id, name=row.name, created_at=row.created_at, revoked_at=row.revoked_at)
        for row in rows
    ]


@router.delete("/api-keys/{key_id}")
def revoke_api_key(
    key_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _: None = Depends(enforce_rate_limit),
) -> dict[str, str]:
    stmt = select(APIKey).where(APIKey.id == key_id, APIKey.user_id == user.id, APIKey.revoked_at.is_(None))
    key_obj = db.execute(stmt).scalar_one_or_none()
    if not key_obj:
        raise api_error(status.HTTP_404_NOT_FOUND, "auth_api_key_not_found", "API key not found")

    key_obj.revoked_at = datetime.utcnow()
    db.commit()
    return {"message": "API key revoked"}
