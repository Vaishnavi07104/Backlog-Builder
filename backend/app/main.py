"""
FastAPI backend for Copilot-like document cleaning web app + Backlog pipeline.
Optimized for low-RAM machines (7GB).
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Any

from fastapi import FastAPI, Depends, File, UploadFile, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import desc

from .db import get_db
from .models import init_db, Session as DBSession, Message as DBMessage
from .schemas import (
    SessionCreate, SessionResponse, MessageResponse,
    CleanTextRequest, CleanTextResponse, CleanFileResponse,
    BacklogPipelineTextRequest, BacklogPipelineResponse,
    Requirement, SessionRenameRequest, DeleteResponse,
    BacklogEditRequest,
)
from .cleaners import (
    detect_input_type, clean_email_text, clean_transcript_text,
    clean_plain_text, clean_pdf_file
)
from .backlog_logic import extract_requirements, generate_backlog, update_backlog
from .msg_utils import extract_msg_to_text

import uuid
from fastapi.responses import FileResponse
from .export_utils import backlog_to_workbook


MAX_RAW_CHARS = 12000
MAX_REQUIREMENTS = 12

init_db()

app = FastAPI(title="Backlog Builder")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = Path("backend/data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

EXPORT_DIR = Path("backend/data/exports")
EXPORT_DIR.mkdir(parents=True, exist_ok=True)




def _truncate(text: str, limit: int = MAX_RAW_CHARS) -> str:
    t = (text or "").strip()
    if len(t) <= limit:
        return t
    return t[:limit] + "\n\n[TRUNCATED]"


def get_iso_timestamp() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def _save_message(db: Session, session_id: int, role: str, content: str, source_type: str, origin: str):
    db.add(DBMessage(
        session_id=session_id,
        role=role,
        content=content,
        created_at=get_iso_timestamp(),
        source_type=source_type,
        origin=origin
    ))


def _parse_requirements(requirements_raw: Any) -> List[Requirement]:
    parsed: List[Requirement] = []
    if not isinstance(requirements_raw, list):
        return parsed
    for item in requirements_raw:
        if not isinstance(item, dict):
            continue
        try:
            parsed.append(Requirement(**item))
        except Exception:
            continue
    return parsed[:MAX_REQUIREMENTS]


def _load_latest_backlog(db: Session, session_id: int) -> Optional[dict]:
    msg = (
        db.query(DBMessage)
        .filter(DBMessage.session_id == session_id, DBMessage.origin == "BACKLOG_JSON")
        .order_by(desc(DBMessage.created_at))
        .first()
    )
    if not msg:
        return None
    try:
        return json.loads(msg.content)
    except Exception:
        return None


def _is_allowed_upload(filename: str) -> bool:
    fn = (filename or "").lower()
    return fn.endswith(".pdf") or fn.endswith(".msg")


def _detect_file_type(filename: str) -> str:
    fn = (filename or "").lower()
    return "msg" if fn.endswith(".msg") else "pdf"


def _safe_filename(filename: str) -> str:
    # Prevent path traversal and Windows weirdness
    return Path(filename or "upload").name or "upload"


def _save_upload(file: UploadFile) -> Path:
    filename = _safe_filename(file.filename or "upload")
    file_path = UPLOAD_DIR / filename
    try:
        contents = file.file.read()
        file_path.write_bytes(contents)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {str(e)}")
    return file_path


def _clean_from_file(file_path: Path, file_type: str) -> str:
    """
    Returns cleaned text for PDF or MSG.
    MSG uses msg_utils; PDF uses clean_pdf_file.
    """
    if file_type == "msg":
        cleaned, _skipped = extract_msg_to_text(str(file_path))
        cleaned = (cleaned or "").strip()
        if not cleaned:
            raise HTTPException(status_code=400, detail="MSG contained no readable text/attachments.")
        return cleaned

    cleaned = clean_pdf_file(str(file_path))
    cleaned = (cleaned or "").strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="PDF contained no readable text.")
    return cleaned


# ======================================================================
# SESSIONS
# ======================================================================
@app.post("/sessions", response_model=SessionResponse)
def create_session(session_create: SessionCreate, db: Session = Depends(get_db)):
    s = DBSession(title=session_create.title, created_at=get_iso_timestamp())
    db.add(s)
    db.commit()
    db.refresh(s)
    return s.to_dict()


@app.get("/sessions", response_model=list[SessionResponse])
def list_sessions(db: Session = Depends(get_db)):
    sessions = db.query(DBSession).order_by(desc(DBSession.created_at)).all()
    return [s.to_dict() for s in sessions]


@app.get("/sessions/{session_id}/messages", response_model=list[MessageResponse])
def get_session_messages(session_id: int, db: Session = Depends(get_db)):
    messages = db.query(DBMessage).filter(DBMessage.session_id == session_id).all()
    return [m.to_dict() for m in messages]


@app.put("/sessions/{session_id}", response_model=SessionResponse)
def rename_session(session_id: int, payload: SessionRenameRequest, db: Session = Depends(get_db)):
    s = db.query(DBSession).filter(DBSession.id == session_id).first()
    if not s:
        raise HTTPException(404, "Session not found")

    title = (payload.title or "").strip()
    if not title:
        raise HTTPException(400, "Title cannot be empty")

    s.title = title[:120]
    db.commit()
    db.refresh(s)
    return s.to_dict()


@app.delete("/sessions/{session_id}", response_model=DeleteResponse)
def delete_session(session_id: int, db: Session = Depends(get_db)):
    s = db.query(DBSession).filter(DBSession.id == session_id).first()
    if not s:
        raise HTTPException(404, "Session not found")

    db.query(DBMessage).filter(DBMessage.session_id == session_id).delete()
    db.delete(s)
    db.commit()
    return {"ok": True}


# ======================================================================
# CLEANING ENDPOINTS
# ======================================================================
@app.post("/clean/text", response_model=CleanTextResponse)
def clean_text(request: CleanTextRequest):
    text = _truncate(request.text)
    detected = detect_input_type(text) if request.input_type == "auto" else request.input_type

    try:
        if detected == "email":
            cleaned = clean_email_text(text)
        elif detected == "transcript":
            cleaned = clean_transcript_text(text)
        else:
            cleaned = clean_plain_text(text)
    except Exception as e:
        raise HTTPException(500, f"Cleaning failed: {e}")

    return CleanTextResponse(cleaned_text=cleaned, detected_type=detected)


@app.post("/clean/file", response_model=CleanFileResponse)
def clean_file(file: UploadFile = File(...)):
    filename = file.filename or ""
    if not _is_allowed_upload(filename):
        raise HTTPException(status_code=400, detail="Only .pdf and .msg files are supported")

    file_type = _detect_file_type(filename)
    file_path = _save_upload(file)

    try:
        cleaned = _clean_from_file(file_path, file_type)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"File cleaning failed: {e}")

    # IMPORTANT: return detected_type as "pdf" or "msg"
    return CleanFileResponse(cleaned_text=cleaned, detected_type=file_type)


# ======================================================================
# BACKLOG PIPELINE
# ======================================================================
@app.post("/pipeline/text", response_model=BacklogPipelineResponse)
def pipeline_text(request: BacklogPipelineTextRequest, db: Session = Depends(get_db)):
    raw = _truncate(request.text)
    if not raw:
        raise HTTPException(400, "Text cannot be empty")

    detected = detect_input_type(raw) if request.input_type == "auto" else request.input_type

    try:
        if detected == "email":
            cleaned = clean_email_text(raw)
        elif detected == "transcript":
            cleaned = clean_transcript_text(raw)
        else:
            cleaned = clean_plain_text(raw)
    except Exception as e:
        raise HTTPException(500, f"Cleaning failed: {e}")

    try:
        req_result = extract_requirements(cleaned, detected)
    except Exception as e:
        raise HTTPException(500, f"Requirement extraction failed: {e}")

    requirements_raw = req_result.get("requirements", [])
    open_q_1 = req_result.get("open_questions", [])

    parsed_requirements = _parse_requirements(requirements_raw)
    if not parsed_requirements:
        raise HTTPException(500, "No valid requirements extracted. Try smaller input or adjust model.")

    try:
        backlog = generate_backlog(parsed_requirements)
    except Exception as e:
        raise HTTPException(500, f"Backlog generation failed: {e}")

    epics = backlog.get("epics", []) or []
    stories = backlog.get("user_stories", []) or []
    open_q_2 = backlog.get("open_questions", []) or []

    open_questions = list(dict.fromkeys((open_q_1 or []) + (open_q_2 or [])))

    if request.session_id:
        _save_message(db, request.session_id, "user", raw, detected, "INLINE")
        _save_message(db, request.session_id, "assistant", json.dumps(backlog, indent=2), detected, "BACKLOG_JSON")
        db.commit()

    return BacklogPipelineResponse(
        detected_type=detected,
        requirements=parsed_requirements,
        epics=epics,
        user_stories=stories,
        open_questions=open_questions,
    )


@app.post("/pipeline/file", response_model=BacklogPipelineResponse)
def pipeline_file(
    file: UploadFile = File(...),
    session_id: Optional[int] = Form(None),
    db: Session = Depends(get_db)
):
    filename = file.filename or ""
    if not _is_allowed_upload(filename):
        raise HTTPException(status_code=400, detail="Only .pdf and .msg files are supported")

    file_type = _detect_file_type(filename)
    file_path = _save_upload(file)

    try:
        cleaned = _clean_from_file(file_path, file_type)
        print("---- CLEANED (first 600 chars) ----")
        print(cleaned[:600])
        print("---- CLEANED (len) ----", len(cleaned))

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"File cleaning failed: {str(e)}")

    try:
        # PDF uses "pdf". MSG behaves like email for prompts.
        source_type_for_prompt = "pdf" if file_type == "pdf" else "email"
        req_result = extract_requirements(cleaned, source_type_for_prompt)
        requirements_raw = req_result.get("requirements", [])
        open_q_1 = req_result.get("open_questions", [])
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Requirement extraction failed: {str(e)}")

    requirements_parsed = _parse_requirements(requirements_raw)
    if not requirements_parsed:
        raise HTTPException(
            status_code=500,
            detail="Requirement extraction returned no valid requirements JSON. Try a shorter file or adjust model."
        )

    try:
        backlog_result = generate_backlog(requirements_parsed)
        epics = backlog_result.get("epics", []) or []
        user_stories = backlog_result.get("user_stories", []) or []
        open_q_2 = backlog_result.get("open_questions", []) or []
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Backlog generation failed: {str(e)}")

    open_questions = list(dict.fromkeys((open_q_1 or []) + (open_q_2 or [])))

    if session_id:
        session = db.query(DBSession).filter(DBSession.id == session_id).first()
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")

        _save_message(db, session_id, "user", f"[Uploaded {file_type.upper()}] {_safe_filename(filename)}", file_type, _safe_filename(filename))
        _save_message(db, session_id, "assistant", cleaned, file_type, "INTERNAL_CLEANED_TEXT")
        _save_message(db, session_id, "assistant", json.dumps(req_result, indent=2), file_type, "REQUIREMENTS_JSON")
        _save_message(db, session_id, "assistant", json.dumps(backlog_result, indent=2), file_type, "BACKLOG_JSON")

        if session.title == "New chat":
            session.title = f"{file_type.upper()}: {_safe_filename(filename)}"
        db.commit()

    return BacklogPipelineResponse(
        detected_type=file_type,  # "pdf" or "msg"
        requirements=requirements_parsed,
        epics=epics,
        user_stories=user_stories,
        open_questions=open_questions
    )


@app.post("/pipeline/edit", response_model=BacklogPipelineResponse)
def pipeline_edit(request: BacklogEditRequest, db: Session = Depends(get_db)):
    session_id = request.session_id
    instruction = (request.instruction or "").strip()
    if not instruction:
        raise HTTPException(400, "Instruction cannot be empty")

    existing = _load_latest_backlog(db, session_id)
    if not existing:
        raise HTTPException(400, "No existing backlog found in this session. Generate backlog first.")

    extra_text = (request.extra_text or "").strip()
    detected = "plain"
    extra_cleaned = ""

    if extra_text:
        detected = detect_input_type(extra_text) if request.input_type == "auto" else request.input_type
        try:
            if detected == "email":
                extra_cleaned = clean_email_text(extra_text)
            elif detected == "transcript":
                extra_cleaned = clean_transcript_text(extra_text)
            else:
                extra_cleaned = clean_plain_text(extra_text)
        except Exception as e:
            raise HTTPException(500, f"Cleaning failed: {e}")

    try:
        updated = update_backlog(existing, instruction, extra_cleaned)
    except Exception as e:
        raise HTTPException(500, f"Backlog edit failed: {e}")

    _save_message(db, session_id, "user", f"[EDIT] {instruction}", "edit", "INLINE")
    _save_message(db, session_id, "assistant", json.dumps(updated, indent=2), "edit", "BACKLOG_JSON")
    db.commit()

    return BacklogPipelineResponse(
        detected_type=detected,
        requirements=[],
        epics=updated.get("epics", []) or [],
        user_stories=updated.get("user_stories", []) or [],
        open_questions=updated.get("open_questions", []) or [],
    )

@app.get("/sessions/{session_id}/export/xlsx")
def export_backlog_xlsx(session_id: int, db: Session = Depends(get_db)):
    backlog = _load_latest_backlog(db, session_id)
    if not backlog:
        raise HTTPException(status_code=404, detail="No backlog found for this session")

    wb = backlog_to_workbook(backlog)

    filename = f"backlog_{session_id}_{uuid.uuid4().hex[:8]}.xlsx"
    out_path = EXPORT_DIR / filename
    wb.save(str(out_path))

    return FileResponse(
        str(out_path),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=filename,
    )



@app.get("/health")
def health():
    return {"status": "ok"}
