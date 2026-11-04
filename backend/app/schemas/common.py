from typing import Any, Generic, TypeVar
from pydantic import BaseModel

T = TypeVar("T")


class ErrorBody(BaseModel):
    code: str
    message: str
    details: Any | None = None


class SuccessResponse(BaseModel, Generic[T]):
    status: str = "success"
    data: T | None = None
    message: str | None = None


class ErrorResponse(BaseModel):
    status: str = "error"
    error: ErrorBody