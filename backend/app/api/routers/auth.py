from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.common import SuccessResponse
from app.schemas.user import TokenOut, UserLogin, UserOut, UserRegister
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/register", response_model=SuccessResponse[UserOut], status_code=201)
def register(data: UserRegister, db: Session = Depends(get_db)):
    user = auth_service.register_user(db, data)
    return SuccessResponse(data=UserOut.model_validate(user), message="User registered")


@router.post("/login", response_model=SuccessResponse[TokenOut])
def login(data: UserLogin, db: Session = Depends(get_db)):
    token, user = auth_service.login_user(db, data)
    return SuccessResponse(
        data=TokenOut(access_token=token, user=UserOut.model_validate(user))
    )


@router.get("/me", response_model=SuccessResponse[UserOut])
def me(current_user: User = Depends(get_current_user)):
    return SuccessResponse(data=UserOut.model_validate(current_user))