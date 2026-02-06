"""
FastAPI backend for Copilot-like document cleaning web app.
"""
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Depends, File, UploadFile, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import desc

from .db import get_db, engine
from .models import init_db, Session as DBSession, Message as DBMessage
from .schemas import (
    SessionCreate, SessionResponse, MessageResponse,
    CleanTextRequest, CleanTextResponse, CleanFileResponse
)
from .cleaners import (
    detect_input_type, clean_email_text, clean_transcript_text,
    clean_plain_text, clean_pdf_file
)

# Initialize database
init_db()

# Create FastAPI app
app = FastAPI(title="Backlog Builder - Chat Cleaner")

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Ensure uploads directory exists
UPLOAD_DIR = Path("backend/data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def get_iso_timestamp() -> str:
    """Get current ISO timestamp."""
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


# ============================================================================
# SESSIONS ENDPOINTS
# ============================================================================

@app.post("/sessions", response_model=SessionResponse)
def create_session(session_create: SessionCreate, db: Session = Depends(get_db)):
    """Create a new chat session."""
    new_session = DBSession(
        title=session_create.title,
        created_at=get_iso_timestamp()
    )
    db.add(new_session)
    db.commit()
    db.refresh(new_session)
    return new_session.to_dict()


@app.get("/sessions", response_model=list[SessionResponse])
def list_sessions(db: Session = Depends(get_db)):
    """List all sessions (newest first)."""
    sessions = db.query(DBSession).order_by(desc(DBSession.created_at)).all()
    return [s.to_dict() for s in sessions]


@app.get("/sessions/{session_id}/messages", response_model=list[MessageResponse])
def get_session_messages(session_id: int, db: Session = Depends(get_db)):
    """Get all messages for a session."""
    session = db.query(DBSession).filter(DBSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    messages = db.query(DBMessage).filter(
        DBMessage.session_id == session_id
    ).order_by(DBMessage.created_at).all()

    return [m.to_dict() for m in messages]


# ============================================================================
# CLEANING ENDPOINTS
# ============================================================================

@app.post("/clean/text", response_model=CleanTextResponse)
def clean_text(
    request: CleanTextRequest,
    db: Session = Depends(get_db)
):
    """
    Clean pasted text (email, transcript, or plain).
    Optionally saves to session history.
    """
    session_id = request.session_id
    text = request.text.strip()

    if not text:
        raise HTTPException(status_code=400, detail="Text cannot be empty")

    # Determine input type
    if request.input_type == "auto":
        detected_type = detect_input_type(text)
    else:
        detected_type = request.input_type  # Use user's hint

    # Clean based on type
    try:
        if detected_type == "email":
            cleaned = clean_email_text(text)
        elif detected_type == "transcript":
            cleaned = clean_transcript_text(text)
        else:  # "plain"
            cleaned = clean_plain_text(text)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Cleaning failed: {str(e)}")

    # Save to session if provided
    if session_id:
        session = db.query(DBSession).filter(DBSession.id == session_id).first()
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")

        # Save user message
        user_msg = DBMessage(
            session_id=session_id,
            role="user",
            content=text,
            created_at=get_iso_timestamp(),
            source_type=detected_type,
            origin="INLINE_TEXT"
        )
        db.add(user_msg)

        # Save assistant message
        assistant_msg = DBMessage(
            session_id=session_id,
            role="assistant",
            content=cleaned,
            created_at=get_iso_timestamp(),
            source_type=detected_type,
            origin="INLINE_TEXT"
        )
        db.add(assistant_msg)

        # Update session title if it's still "New chat"
        if session.title == "New chat":
            title_preview = text[:60].replace("\n", " ").strip()
            session.title = title_preview

        db.commit()

    return CleanTextResponse(
        cleaned_text=cleaned,
        detected_type=detected_type
    )


@app.post("/clean/file", response_model=CleanFileResponse)
def clean_file(
    file: UploadFile = File(...),
    session_id: Optional[int] = Form(None),
    input_type: str = Form("pdf"),
    db: Session = Depends(get_db)
):
    """
    Clean uploaded PDF file.
    Optionally saves to session history.
    """
    if file.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail="Only PDF files are supported")

    # Save uploaded file
    file_path = UPLOAD_DIR / file.filename
    try:
        contents = file.file.read()
        with open(file_path, "wb") as f:
            f.write(contents)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {str(e)}")

    # Extract and clean
    try:
        cleaned = clean_pdf_file(str(file_path))
    except ValueError as e:
        # No text extracted
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF cleaning failed: {str(e)}")

    # Save to session if provided
    if session_id:
        session = db.query(DBSession).filter(DBSession.id == session_id).first()
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")

        # Save user message (file upload)
        user_msg = DBMessage(
            session_id=session_id,
            role="user",
            content=f"[Uploaded PDF] {file.filename}",
            created_at=get_iso_timestamp(),
            source_type="pdf",
            origin=file.filename
        )
        db.add(user_msg)

        # Save assistant message
        assistant_msg = DBMessage(
            session_id=session_id,
            role="assistant",
            content=cleaned,
            created_at=get_iso_timestamp(),
            source_type="pdf",
            origin=file.filename
        )
        db.add(assistant_msg)

        # Update session title if it's still "New chat"
        if session.title == "New chat":
            session.title = f"PDF: {file.filename}"

        db.commit()

    return CleanFileResponse(
        cleaned_text=cleaned,
        detected_type="pdf"
    )


@app.get("/health")
def health_check():
    """Health check endpoint."""
    return {"status": "ok"}
