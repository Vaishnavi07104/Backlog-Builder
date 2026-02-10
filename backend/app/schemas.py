"""
Pydantic request/response schemas.
"""
from __future__ import annotations

from pydantic import BaseModel, field_validator
from typing import Optional, List, Literal, Any


# -------------------------
# Sessions / Messages
# -------------------------
class SessionCreate(BaseModel):
    title: str = "New chat"


class SessionRenameRequest(BaseModel):
    title: str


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


# -------------------------
# Cleaning
# -------------------------
class CleanTextRequest(BaseModel):
    session_id: Optional[int] = None
    input_type: str = "auto"
    text: str


class CleanTextResponse(BaseModel):
    cleaned_text: str
    detected_type: str


# ✅ CHANGE: lock detected_type to known file types
class CleanFileResponse(BaseModel):
    cleaned_text: str
    detected_type: Literal["pdf", "msg"]


# -------------------------
# Backlog pipeline
# -------------------------
RequirementType = Literal[
    "functional",
    "nonfunctional",
    "constraint",
    "out_of_scope",
    "open_question",
]


def _normalize_requirement_type(v: Any) -> str:
    if v is None:
        return "functional"

    s = str(v).strip().lower()

    if "|" in s:
        s = s.split("|")[0].strip()

    s = s.replace("-", "").replace(" ", "")

    if s in {"nonfunctional", "nonfunc", "nfr", "nonfunctionalrequirements"}:
        return "nonfunctional"
    if s in {"functional", "func"}:
        return "functional"
    if "nonfunctional" in s:
        return "nonfunctional"
    if s in {"constraint", "constraints"}:
        return "constraint"
    if s in {"outofscope", "outscope"}:
        return "out_of_scope"
    if s in {"openquestion", "question", "openquestions"}:
        return "open_question"

    if "non" in s and "functional" in s:
        return "nonfunctional"

    return "functional"


class Requirement(BaseModel):
    req_id: str
    type: RequirementType
    statement: str
    source_snippet: str
    tags: List[str] = []
    confidence: Literal["low", "medium", "high"] = "medium"

    @field_validator("type", mode="before")
    @classmethod
    def normalize_type(cls, v):
        return _normalize_requirement_type(v)


class AcceptanceCriterion(BaseModel):
    given: str
    when: str
    then: str


class UserStory(BaseModel):
    story_id: str
    epic: Optional[str] = None
    user_story: str
    description: str
    acceptance_criteria: List[AcceptanceCriterion]
    priority: Literal["Must", "Should", "Could"] = "Should"
    linked_requirements: List[str] = []


class BacklogPipelineTextRequest(BaseModel):
    session_id: Optional[int] = None
    input_type: str = "auto"
    text: str
    instruction: Optional[str] = None   # optional edit instruction


class BacklogEditRequest(BaseModel):
    session_id: int
    instruction: str
    extra_text: Optional[str] = None
    input_type: str = "auto"


class BacklogPipelineResponse(BaseModel):
    detected_type: str
    requirements: List[Requirement]
    epics: List[str] = []
    user_stories: List[UserStory]
    open_questions: List[str] = []


class DeleteResponse(BaseModel):
    ok: bool = True
