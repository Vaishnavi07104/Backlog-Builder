"""
ingest_pdf.py — Extract text from PDF + Clean (NO chunking) using Ollama gemma3:1b

What it does:
✅ Reads a PDF
   - First tries native text extraction (pdfplumber)
   - If no text found and --ocr is passed, uses PaddleOCR as fallback
✅ Normalizes extracted text (light formatting only)
✅ Sends to Ollama (gemma3:1b) for cleaning (requirements-focused)
✅ Saves a single cleaned .txt in output/

Install (minimum):
  pip install requests pdfplumber

Optional OCR (only if you use --ocr):
  pip install paddleocr paddlepaddle pillow pdf2image numpy
  (Windows: install Poppler and add poppler/bin to PATH for pdf2image)

Run (used by main.py):
  python ingest_pdf.py --pdf "D:/path/to/file.pdf" --out-dir output --user unknown
  python ingest_pdf.py --pdf "D:/path/to/scanned.pdf" --ocr --out-dir output
"""

from __future__ import annotations

import argparse
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests
import pdfplumber  # type: ignore

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "gemma3:1b"

# Optional OCR deps (only used if --ocr)
PADDLE_OCR_AVAILABLE = False
try:
    from paddleocr import PaddleOCR  # type: ignore
    from PIL import Image  # type: ignore
    import numpy as np  # type: ignore
    from pdf2image import convert_from_path  # type: ignore

    PADDLE_OCR_AVAILABLE = True
except Exception:
    PADDLE_OCR_AVAILABLE = False


@dataclass
class CleanedPDF:
    doc_id: str
    source_type: str
    origin: str
    file_type: str
    meta: Dict[str, str]
    cleaned_text: str
    warnings: List[str]


def utc_now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def extract_pdf_text_native(pdf_path: Path) -> Tuple[str, Dict[str, str], List[str]]:
    warnings: List[str] = []
    pages_text: List[str] = []

    with pdfplumber.open(str(pdf_path)) as pdf:
        meta = {"pages": str(len(pdf.pages))}
        for idx, page in enumerate(pdf.pages, start=1):
            t = (page.extract_text() or "").strip()
            if t:
                pages_text.append(f"--- Page {idx} ---\n{t}")

    out = "\n\n".join(pages_text).strip()
    if not out:
        warnings.append("No native text extracted (PDF may be scanned/image-based).")
    return out, meta, warnings


_OCR_ENGINE: Optional["PaddleOCR"] = None


def get_ocr_engine() -> "PaddleOCR":
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        if not PADDLE_OCR_AVAILABLE:
            raise RuntimeError("OCR requested but PaddleOCR deps are not installed.")
        _OCR_ENGINE = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
    return _OCR_ENGINE


def ocr_image_to_text(img: "Image.Image") -> str:
    ocr = get_ocr_engine()
    arr = np.array(img.convert("RGB"))
    result = ocr.ocr(arr, cls=True)

    lines: List[str] = []
    for block in (result or []):
        for item in (block or []):
            if not item or len(item) < 2:
                continue
            text_score = item[1]
            if isinstance(text_score, (list, tuple)) and len(text_score) >= 1:
                t = str(text_score[0]).strip()
                if t:
                    lines.append(t)
    return "\n".join(lines).strip()


def extract_pdf_text_ocr(pdf_path: Path, *, dpi: int = 220) -> Tuple[str, Dict[str, str], List[str]]:
    warnings: List[str] = []
    if not PADDLE_OCR_AVAILABLE:
        return "", {}, ["OCR requested but PaddleOCR/pdf2image deps missing."]

    images = convert_from_path(str(pdf_path), dpi=dpi)
    meta = {"ocr_pages": str(len(images)), "ocr_dpi": str(dpi)}

    pages_text: List[str] = []
    for i, img in enumerate(images, start=1):
        txt = ocr_image_to_text(img)
        if txt.strip():
            pages_text.append(f"--- Page {i} (OCR) ---\n{txt}")

    out = "\n\n".join(pages_text).strip()
    if not out:
        warnings.append("OCR produced empty text.")
    return out, meta, warnings


def normalize_extracted_text(raw: str) -> str:
    """
    Minimal normalization (formatting only):
    - normalize newlines and spaces
    - ensure bullets/numbered items appear on new lines when possible
    """
    t = (raw or "").strip()
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"[ \t]+", " ", t)

    # Encourage structure
    t = re.sub(r"\s(\d+\.)\s+", r"\n\1 ", t)       # "1. "
    t = re.sub(r"\s(\d+\))\s+", r"\n\1 ", t)       # "1) "
    t = re.sub(r"\s-\s*", r"\n- ", t)              # "- "
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    t = re.sub(r"^\n+", "", t)
    return t


def ollama_clean_pdf_only(extracted_text: str) -> str:
    system = "You follow instructions exactly."
    user = f"""
TASK: Clean this extracted PDF text and return ONLY the main requirements / scope / decisions.

REMOVE COMPLETELY:
- Page headers/footers (repeated lines, page numbers)
- Table of contents, indexes (unless they contain requirements)
- Copyright/legal boilerplate
- Greetings/signatures (if this PDF contains email-like text)
- Random noise from OCR (broken characters, repeated fragments)
- Duplicates / repeated paragraphs

KEEP ONLY:
- Problem statement
- Scope (in-scope / out-of-scope)
- Functional requirements
- Non-functional requirements (performance, security, roles, compliance, constraints)
- Assumptions, risks, open questions
- Any measurable details (counts, time, SLAs)

OUTPUT RULES:
- Output ONLY the cleaned text.
- No JSON, no markdown, no headings, no explanations.
- Use short paragraphs or bullets if it helps readability.
- Do NOT invent content.

PDF_TEXT:
<<<
{extracted_text}
>>>
""".strip()

    payload = {
        "model": MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "stream": False,
        "options": {"temperature": 0.0},
    }

    print("\n⏳ Calling Ollama (pdf clean-only)...", flush=True)
    r = requests.post(OLLAMA_URL, json=payload, timeout=360)
    r.raise_for_status()
    out = r.json()["message"]["content"]
    print("✅ Ollama responded.", flush=True)
    return out.strip()


def save_cleaned_txt(out_dir: Path, cleaned: CleanedPDF) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{cleaned.doc_id}_pdf_cleaned.txt"

    lines: List[str] = []
    lines.append("=== METADATA ===")
    lines.append(f"doc_id: {cleaned.doc_id}")
    lines.append(f"source_type: {cleaned.source_type}")
    lines.append(f"origin: {cleaned.origin}")
    lines.append(f"file_type: {cleaned.file_type}")
    lines.append(f"created_at_utc: {utc_now_iso()}")
    for k, v in cleaned.meta.items():
        lines.append(f"{k}: {v}")
    if cleaned.warnings:
        lines.append("warnings: " + " | ".join(cleaned.warnings))
    lines.append("")
    lines.append("=== CLEANED_TEXT ===")
    lines.append(cleaned.cleaned_text.strip())

    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def main() -> None:
    ap = argparse.ArgumentParser(description="Extract text from PDF and clean using Ollama gemma3:1b")
    ap.add_argument("--pdf", required=True, help="Path to PDF file")
    ap.add_argument("--out-dir", default="output", help="Output folder for cleaned .txt files")
    ap.add_argument("--user", default="unknown", help="User id/email (for metadata)")
    ap.add_argument("--ocr", action="store_true", help="Use OCR fallback if native text is empty")
    ap.add_argument("--ocr-dpi", type=int, default=220, help="OCR DPI (default: 220)")

    args = ap.parse_args()

    pdf_path = Path(args.pdf).expanduser().resolve()
    if not pdf_path.exists():
        print(f"❌ PDF not found: {pdf_path}")
        return
    if pdf_path.suffix.lower() != ".pdf":
        print("❌ Input file must be a .pdf")
        return

    doc_id = str(uuid.uuid4())
    warnings: List[str] = []
    meta: Dict[str, str] = {"submitted_by": args.user}

    native_text, native_meta, w = extract_pdf_text_native(pdf_path)
    meta.update(native_meta)
    warnings.extend(w)

    extracted = native_text
    if (not extracted.strip()) and args.ocr:
        if not PADDLE_OCR_AVAILABLE:
            warnings.append("OCR requested but PaddleOCR/pdf2image not installed.")
        else:
            ocr_text, ocr_meta, w2 = extract_pdf_text_ocr(pdf_path, dpi=args.ocr_dpi)
            meta.update(ocr_meta)
            warnings.extend(w2)
            extracted = ocr_text

    if not extracted.strip():
        print("❌ No text extracted from PDF. Try --ocr (and install OCR deps).")
        cleaned = CleanedPDF(
            doc_id=doc_id,
            source_type="pdf_text",
            origin=str(pdf_path),
            file_type="application/pdf",
            meta=meta,
            cleaned_text="",
            warnings=warnings + ["EMPTY_EXTRACTED_TEXT"],
        )
        out_path = save_cleaned_txt(Path(args.out_dir).expanduser().resolve(), cleaned)
        print(f"✅ Saved (empty) cleaned file to: {out_path}")
        return

    normalized = normalize_extracted_text(extracted)

    try:
        slm_out = ollama_clean_pdf_only(normalized)
    except Exception as e:
        print(f"❌ SLM cleaning failed: {e}")
        return

    final_text = slm_out.strip()
    if not final_text:
        warnings.append("EMPTY_AFTER_SLM_CLEAN")

    cleaned = CleanedPDF(
        doc_id=doc_id,
        source_type="pdf_text",
        origin=str(pdf_path),
        file_type="application/pdf",
        meta=meta,
        cleaned_text=final_text,
        warnings=warnings,
    )

    out_dir = Path(args.out_dir).expanduser().resolve()
    out_path = save_cleaned_txt(out_dir, cleaned)
    print(f"\n✅ Saved cleaned PDF text to: {out_path}")
    if warnings:
        print(f"⚠️ Warnings: {warnings}")


if __name__ == "__main__":
    main()
