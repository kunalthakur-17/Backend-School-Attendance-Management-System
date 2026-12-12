from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.security import create_access_token, get_current_user, verify_password
from app.models.models import User
from app.schemas.schemas import LoginRequest, TokenResponse, UserOut

router = APIRouter(prefix="/auth", tags=["Authentication"])


def build_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role.name if user.role else "",
        is_active=user.is_active,
        teacher_id=user.teacher_profile.id if user.teacher_profile else None,
        student_id=user.student_profile.id if user.student_profile else None,
        parent_id=user.parent_profile.id if user.parent_profile else None,
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = (
        db.query(User)
        .options(
            joinedload(User.role),
            joinedload(User.teacher_profile),
            joinedload(User.student_profile),
            joinedload(User.parent_profile),
        )
        .filter(User.email == payload.email.lower().strip())
        .first()
    )
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )
    role_name = user.role.name if user.role else ""
    token = create_access_token(subject=str(user.id), role=role_name)
    return TokenResponse(access_token=token, user=build_user_out(user))


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return build_user_out(current_user)
