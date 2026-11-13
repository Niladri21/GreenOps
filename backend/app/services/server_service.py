import uuid

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.server import Server
from app.models.user import User
from app.schemas.server import ServerCreate, ServerUpdate


def list_servers(db: Session, user: User, skip: int = 0, limit: int = 50):
    return (
        db.query(Server)
        .filter(Server.user_id == user.id)
        .order_by(Server.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def get_server(db: Session, user: User, server_id: uuid.UUID) -> Server:
    server = (
        db.query(Server)
        .filter(Server.id == server_id, Server.user_id == user.id)
        .first()
    )
    if not server:
        raise HTTPException(status_code=404, detail="Server not found")
    return server


def _commit(db: Session):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="A server with this hostname already exists"
        )


def create_server(db: Session, user: User, data: ServerCreate) -> Server:
    server = Server(user_id=user.id, **data.model_dump())
    db.add(server)
    _commit(db)
    db.refresh(server)
    return server


def update_server(
    db: Session, user: User, server_id: uuid.UUID, data: ServerUpdate
) -> Server:
    server = get_server(db, user, server_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(server, field, value)
    _commit(db)
    db.refresh(server)
    return server


def delete_server(db: Session, user: User, server_id: uuid.UUID) -> None:
    server = get_server(db, user, server_id)
    db.delete(server)
    db.commit()