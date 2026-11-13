import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.common import SuccessResponse
from app.schemas.server import ServerCreate, ServerOut, ServerUpdate
from app.services import server_service

router = APIRouter(prefix="/infrastructure", tags=["Infrastructure"])


@router.get("/servers", response_model=SuccessResponse[list[ServerOut]])
def list_servers(
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    servers = server_service.list_servers(db, current_user, skip, limit)
    return SuccessResponse(data=[ServerOut.model_validate(s) for s in servers])


@router.post("/servers", response_model=SuccessResponse[ServerOut], status_code=201)
def create_server(
    data: ServerCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    server = server_service.create_server(db, current_user, data)
    return SuccessResponse(data=ServerOut.model_validate(server), message="Server created")


@router.get("/servers/{server_id}", response_model=SuccessResponse[ServerOut])
def get_server(
    server_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    server = server_service.get_server(db, current_user, server_id)
    return SuccessResponse(data=ServerOut.model_validate(server))


@router.patch("/servers/{server_id}", response_model=SuccessResponse[ServerOut])
def update_server(
    server_id: uuid.UUID,
    data: ServerUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    server = server_service.update_server(db, current_user, server_id, data)
    return SuccessResponse(data=ServerOut.model_validate(server), message="Server updated")


@router.delete("/servers/{server_id}", response_model=SuccessResponse[None])
def delete_server(
    server_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    server_service.delete_server(db, current_user, server_id)
    return SuccessResponse(message="Server deleted")