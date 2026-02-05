"""
slm_transcript_clean_strict.py — Ingest + CLEAN meeting transcripts (NO chunking) using Ollama gemma3:1b

Goal:
✅ Interactive: paste meeting transcript (one-line or multi-line)
✅ Normalize (so SLM understands structure)
✅ SLM cleans transcript:
   - remove greetings/introductions/small talk
   - remove fillers (um/uh/okay/thanks etc.) where they add no value
   - remove off-topic chatter and logistics (audio issues, “can you hear me”)
   - remove repeated lines / timestamps noise if present
   - keep ONLY requirements, decisions, actions, constraints, open questions
✅ Deterministic enforcement:
   - remove common chatter lines even if SLM misses them
✅ Output: single cleaned .txt (no chunks)

Install:
  pip install requests

Run:
  python slm_transcript_clean_strict.py --out-dir output --user unknown
"""

from __future__ import annotations

import argparse
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import requests

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "gemma3:1b"


@dataclass
class CleanedTranscript:
    doc_id: str
    source_type: str
    origin: str
    file_type: str
    meta: Dict[str, str]
    cleaned_text: str
    warnings: List[str]


def utc_now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


def prompt_multiline_text() -> str:
    print("\nPaste the meeting transcript (one-line or multi-line is fine).")
    print("Finish by typing a single line:  ::END  (or END) and press Enter\n")
    lines: List[str] = []
    while True:
        line = input()
        if line.strip().upper() in {"::END", "END"}:
            break
        lines.append(line)
    return "\n".join(lines).strip()


# -----------------------------
# Minimal normalization for transcripts
# -----------------------------
def normalize_transcript_text(raw: str) -> str:
    """
    Normalize transcript to improve SLM cleaning:
    - normalize whitespace
    - ensure speaker turns start on new lines when possible
    - normalize timestamps into separate lines
    """
    t = (raw or "").strip()
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"[ \t]+", " ", t)

    # Put timestamps on their own line (common formats)
    t = re.sub(r"\s(\d{1,2}:\d{2}(:\d{2})?\s?(AM|PM|am|pm)?)\s", r"\n\1\n", t)
    t = re.sub(r"\s(\[\d{1,2}:\d{2}(:\d{2})?\])\s", r"\n\1\n", t)

    # Put speaker labels on new line: "Name:" or "Speaker 1:"
    t = re.sub(r"\s([A-Z][A-Za-z0-9_\- ]{0,30}):\s", r"\n\1: ", t)

    # Collapse excessive newlines
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    t = re.sub(r"^\n+", "", t)
    return t


# -----------------------------
# SLM clean-only for transcripts
# -----------------------------
def ollama_clean_transcript_only(transcript_text: str) -> str:
    system = "You follow instructions exactly."
    user = f"""
TASK: Clean this meeting transcript and return ONLY the important product/engineering content.

REMOVE COMPLETELY:
- Greetings/introductions: hi/hello/good morning, "how are you", roll call, thanks at start/end
- Small talk and unrelated chatter
- Logistics: "can you hear me", "share screen", "network issue", "mute/unmute", "join/leave"
- Fillers with no meaning: um/uh/okay/like/you know (when they don't affect meaning)
- Repeated lines caused by transcription
- Pure timestamps if they carry no meaning
- Speaker labels can be removed unless needed for clarity

KEEP ONLY:
- Requirements (functional + non-functional)
- Decisions and agreements
- Action items (who will do what, even if person name unknown)
- Constraints / assumptions
- Open questions / risks / blockers
- Scope / out-of-scope mentions
- Any measurable detail (time, deadlines, counts)

OUTPUT RULES:
- Output ONLY the cleaned main text.
- No JSON, no markdown, no headings, no explanations.
- Use short paragraphs or bullets if it helps readability.
- Do NOT invent content. If unclear, keep it as-is rather than guessing.

TRANSCRIPT_TEXT:
<<<
{transcript_text}
>>>
""".strip()

    payload = {
        "model": MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "stream": False,
        "options": {"temperature": 0.0},
    }

    print("\n⏳ Calling Ollama (transcript clean-only)...", flush=True)
    r = requests.post(OLLAMA_URL, json=payload, timeout=300)
    r.raise_for_status()
    out = r.json()["message"]["content"]
    print("✅ Ollama responded.", flush=True)
    return out.strip()


# -----------------------------
# Deterministic enforcement: remove obvious chatter if still present
# -----------------------------
CHATTER_LINE_RE = re.compile(
    r"(?i)^\s*("
    r"hi|hello|good\s+morning|good\s+afternoon|good\s+evening|thanks|thank\s+you|"
    r"how\s+are\s+you|welcome|nice\s+to\s+meet|"
    r"can\s+you\s+hear\s+me|you\s+are\s+on\s+mute|mute|unmute|"
    r"share\s+screen|screen\s+share|"
    r"network\s+issue|internet\s+issue|audio\s+issue|video\s+issue|"
    r"joining|joined|leaving|left|"
    r"let's\s+start|let\s+us\s+start"
    r")\b.*$"
)

PURE_TIMESTAMP_RE = re.compile(
    r"^\s*(\[\d{1,2}:\d{2}(:\d{2})?\]|\d{1,2}:\d{2}(:\d{2})?\s?(AM|PM|am|pm)?)\s*$"
)

FILLER_ONLY_RE = re.compile(r"(?i)^\s*(um+|uh+|okay+|ok+|like|you\s+know|hmm+)\s*$")


def enforce_strict_transcript_rules(text: str) -> str:
    if not text:
        return ""
    t = text.replace("\r\n", "\n").replace("\r", "\n")

    out_lines: List[str] = []
    for line in t.split("\n"):
        s = line.strip()
        if not s:
            out_lines.append("")
            continue
        if PURE_TIMESTAMP_RE.match(s):
            continue
        if FILLER_ONLY_RE.match(s):
            continue
        if CHATTER_LINE_RE.match(s):
            continue
        out_lines.append(line)

    out = "\n".join(out_lines).strip()
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def save_cleaned_txt(out_dir: Path, cleaned: CleanedTranscript) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{cleaned.doc_id}_transcript_cleaned.txt"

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
    ap = argparse.ArgumentParser(description="Clean meeting transcripts using Ollama gemma3:1b")
    ap.add_argument("--out-dir", default="output", help="Output folder for cleaned .txt files")
    ap.add_argument("--user", default="unknown", help="User id/email (for metadata)")
    args = ap.parse_args()

    raw = prompt_multiline_text()
    if not raw:
        print("❌ Empty input.")
        return

    doc_id = str(uuid.uuid4())
    warnings: List[str] = []

    normalized = normalize_transcript_text(raw)

    try:
        slm_out = ollama_clean_transcript_only(normalized)
    except Exception as e:
        print(f"❌ SLM cleaning failed: {e}")
        return

    final_text = enforce_strict_transcript_rules(slm_out)

    if not final_text:
        warnings.append("EMPTY_AFTER_PROCESSING")

    # If output is suspiciously short, warn
    if len(final_text.split()) < 25:
        warnings.append("OUTPUT_TOO_SHORT_MODEL_MAY_HAVE_DROPPED_CONTENT")

    cleaned = CleanedTranscript(
        doc_id=doc_id,
        source_type="meeting_transcript",
        origin="INLINE_TEXT",
        file_type="text/plain",
        meta={"submitted_by": args.user},
        cleaned_text=final_text,
        warnings=warnings,
    )

    out_dir = Path(args.out_dir).expanduser().resolve()
    out_path = save_cleaned_txt(out_dir, cleaned)
    print(f"\n✅ Saved cleaned transcript to: {out_path}")
    if warnings:
        print(f"⚠️ Warnings: {warnings}")


if __name__ == "__main__":
    main()
