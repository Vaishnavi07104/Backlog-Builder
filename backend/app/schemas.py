"""
Pydantic request/response schemas.
"""
from pydantic import BaseModel
from typing import Optional, List


class SessionCreate(BaseModel):
    title: str = "New chat"


class SessionResponse(BaseModel):
    id: int
    title: str
    created_at: str

    class Config:
        from_attributes = True


class MessageResponse(BaseModel):
    id: int
    session_id: int
    role: str
    content: str
    created_at: str
    source_type: Optional[str] = None
    origin: Optional[str] = None

    class Config:
        from_attributes = True


class CleanTextRequest(BaseModel):
    session_id: Optional[int] = None
    input_type: str = "auto"  # "auto", "email", "transcript", "plain"
    text: str


class CleanTextResponse(BaseModel):
    cleaned_text: str
    detected_type: str  # "email", "transcript", "plain"


class CleanFileResponse(BaseModel):
    cleaned_text: str
    detected_type: str  # "pdf"
