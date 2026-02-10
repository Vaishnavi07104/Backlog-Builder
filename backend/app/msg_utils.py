from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import List, Tuple, Optional

import extract_msg

from .cleaners import clean_pdf_file, clean_plain_text


# -----------------------------
# Optional OCR (lazy)
# -----------------------------
_PADDLE_OCR = None
_PADDLE_ERR: Optional[str] = None


def _get_ocr():
    global _PADDLE_OCR, _PADDLE_ERR
    if _PADDLE_OCR is not None:
        return _PADDLE_OCR
    if _PADDLE_ERR is not None:
        return None
    try:
        from paddleocr import PaddleOCR
        _PADDLE_OCR = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
        return _PADDLE_OCR
    except Exception as e:
        _PADDLE_ERR = str(e)
        return None


def _ocr_image(path: str) -> str:
    ocr = _get_ocr()
    if ocr is None:
        return ""
    try:
        res = ocr.ocr(path, cls=True)
        lines: List[str] = []
        for page in res or []:
            for row in page or []:
                try:
                    lines.append(row[1][0])
                except Exception:
                    pass
        return "\n".join(lines).strip()
    except Exception:
        return ""


# -----------------------------
# Helpers
# -----------------------------
def _safe(name: str) -> str:
    return re.sub(r"[^\w\-.]+", "_", name or "file")[:120]


def _read_txt(p: str) -> str:
    return Path(p).read_text(errors="ignore")


def _read_docx(p: str) -> str:
    from docx import Document
    d = Document(p)
    return "\n".join(x.text for x in d.paragraphs)


def _read_pptx(p: str) -> str:
    from pptx import Presentation
    prs = Presentation(p)
    out: List[str] = []
    for s in prs.slides:
        for sh in s.shapes:
            if hasattr(sh, "text"):
                out.append(sh.text)
    return "\n".join(out)


def _html_to_text(html: str) -> str:
    if not html:
        return ""
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        return soup.get_text("\n")
    except Exception:
        # fallback: strip tags very roughly
        return re.sub(r"<[^>]+>", " ", html)


def _rtf_to_text(rtf: str) -> str:
    if not rtf:
        return ""
    try:
        from striprtf.striprtf import rtf_to_text
        return rtf_to_text(rtf)
    except Exception:
        return ""


def _extract_best_body(msg: extract_msg.Message) -> str:
    """
    Try plain body -> htmlBody -> rtfBody
    """
    body = getattr(msg, "body", "") or ""
    if body.strip():
        return body

    html = getattr(msg, "htmlBody", "") or ""
    if html.strip():
        return _html_to_text(html)

    rtf = getattr(msg, "rtfBody", "") or ""
    if rtf.strip():
        return _rtf_to_text(rtf)

    return ""


def _extract_attachment_bytes(att) -> Tuple[Optional[bytes], str]:
    """
    Works across extract_msg versions:
    - Prefer att.data if exists
    - Else use att.save() to temp dir and read bytes back
    """
    name = getattr(att, "longFilename", None) or getattr(att, "shortFilename", None) or "attachment"
    name = _safe(name)

    data = getattr(att, "data", None)
    if isinstance(data, (bytes, bytearray)) and data:
        return bytes(data), name

    # fallback: save to temp dir and read file bytes
    try:
        with tempfile.TemporaryDirectory() as td:
            if hasattr(att, "save"):
                try:
                    att.save(customPath=td)
                except TypeError:
                    att.save(td)

            files = list(Path(td).glob("*"))
            if not files:
                return None, name
            files.sort(key=lambda x: x.stat().st_mtime, reverse=True)
            b = files[0].read_bytes()
            return b, _safe(files[0].name)
    except Exception:
        return None, name


# -----------------------------
# Main entry
# -----------------------------
def extract_msg_to_text(
    msg_path: str,
    max_attachments: int = 10,
    max_mb: int = 8,
) -> Tuple[str, List[str]]:
    skipped: List[str] = []

    msg = extract_msg.Message(msg_path)

    subject = getattr(msg, "subject", "") or ""
    sender = getattr(msg, "sender", "") or ""
    to = getattr(msg, "to", "") or ""
    cc = getattr(msg, "cc", "") or ""
    date = getattr(msg, "date", "") or ""

    raw_body = _extract_best_body(msg)
    body = clean_plain_text(raw_body)

    parts: List[str] = [
        "EMAIL (.msg)",
        f"Subject: {subject}",
        f"From: {sender}",
        f"To: {to}",
        f"Cc: {cc}",
        f"Date: {date}",
        "",
        body.strip(),
        "",
        "ATTACHMENTS:",
    ]

    attachments = getattr(msg, "attachments", None) or []
    count = 0

    for att in attachments:
        if count >= max_attachments:
            skipped.append("Too many attachments")
            break

        data, name = _extract_attachment_bytes(att)
        if not data:
            skipped.append(f"{name}: no data")
            continue

        if len(data) > max_mb * 1024 * 1024:
            skipped.append(f"{name}: too large")
            continue

        ext = Path(name).suffix.lower()

        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tf:
            tmp_path = tf.name
            tf.write(data)

        text = ""
        try:
            if ext == ".pdf":
                text = clean_pdf_file(tmp_path)
            elif ext == ".txt":
                text = _read_txt(tmp_path)
            elif ext == ".docx":
                text = _read_docx(tmp_path)
            elif ext == ".pptx":
                text = _read_pptx(tmp_path)
            elif ext in {".png", ".jpg", ".jpeg"}:
                text = _ocr_image(tmp_path)
                if not text.strip() and _PADDLE_ERR:
                    skipped.append(f"{name}: OCR unavailable ({_PADDLE_ERR})")
            else:
                skipped.append(f"{name}: unsupported attachment {ext or '(no ext)'}")
        finally:
            try:
                os.remove(tmp_path)
            except Exception:
                pass

        if text.strip():
            parts.append(f"\n--- {name} ---\n{text.strip()}")
            count += 1

    try:
        msg.close()
    except Exception:
        pass

    combined = "\n".join(parts).strip()
    combined = clean_plain_text(combined)
    return combined, skipped
