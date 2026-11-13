import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Environment = Literal["local", "cloud", "production"]
Status = Literal["online", "offline"]


class ServerCreate(BaseModel):
    server_name: str = Field(min_length=1, max_length=100)
    hostname: str = Field(min_length=1, max_length=255)
    operating_system: str = Field(min_length=1, max_length=100)
    environment: Environment = "local"
    status: Status = "offline"


class ServerUpdate(BaseModel):
    server_name: str | None = Field(default=None, min_length=1, max_length=100)
    hostname: str | None = Field(default=None, min_length=1, max_length=255)
    operating_system: str | None = Field(default=None, min_length=1, max_length=100)
    environment: Environment | None = None
    status: Status | None = None


class ServerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    server_name: str
    hostname: str
    operating_system: str
    environment: str
    status: str
    created_at: datetime