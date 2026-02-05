"""
slm_email_clean_strict_v2.py — Clean ONLY (no chunking), works for one-line or multi-line pasted emails

Problem you faced:
- When email is pasted as ONE LINE, gemma3:1b often returns only the subject.
Fix:
- Minimal normalization: insert newlines before common headers/sections/bullets
- Then SLM clean
- Then deterministic signature cut (Regards/Thanks/etc -> end)

Install:
  pip install requests

Run:
  python slm_email_clean_strict_v2.py --out-dir output --user unknown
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
class CleanedEmail:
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
    print("\nPaste the full email (one-line or multi-line is fine).")
    print("Finish by typing a single line:  ::END  (or END) and press Enter\n")
    lines: List[str] = []
    while True:
        line = input()
        if line.strip().upper() in {"::END", "END"}:
            break
        lines.append(line)
    return "\n".join(lines).strip()


# -----------------------------
# Minimal normalization for one-line pasted emails
# (NOT cleaning; only formatting so SLM can understand structure)
# -----------------------------
HEADER_KEYS = ["From:", "To:", "CC:", "Cc:", "BCC:", "Bcc:", "Date:", "Subject:"]


def normalize_email_text(raw: str) -> str:
    """
    Convert "one-liner" pasted email into readable multi-line format by:
    - putting each header on its own line
    - putting common section labels on their own line
    - normalizing bullets

    This is intentionally minimal and deterministic.
    """
    t = (raw or "").strip()
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"[ \t]+", " ", t)

    # If it's already multi-line enough, still normalize lightly
    # Insert newline before each header key when it appears mid-line
    for k in HEADER_KEYS:
        t = re.sub(rf"\s*({re.escape(k)})\s*", r"\n\1 ", t)

    # Put major section labels on their own line
    section_markers = [
        "Hi Team,",
        "Hello,",
        "Hi,",
        "Dear Team,",
        "Dear Sir",
        "Dear Madam",
        "Scope (Phase 1):",
        "Scope:",
        "Notifications:",
        "Non-functional:",
        "Non functional:",
        "Out of scope",
        "Out-of-scope",
        "Regards,",
        "Thanks,",
        "Best regards,",
        "Sincerely,",
    ]
    for m in section_markers:
        t = re.sub(rf"\s*({re.escape(m)})\s*", r"\n\1\n", t)

    # Put numbered items on new lines: "1) ... 2) ..."
    t = re.sub(r"\s(\d+\))\s*", r"\n\1 ", t)

    # Put dash bullets on new lines when pasted inline
    t = re.sub(r"\s-\s*", r"\n- ", t)

    # Collapse too many newlines
    t = re.sub(r"\n{3,}", "\n\n", t).strip()

    # Remove leading blank lines produced by header insertion
    t = re.sub(r"^\n+", "", t)
    return t


def ollama_clean_only(email_text: str) -> str:
    system = "You follow instructions exactly."
    user = f"""
TASK: Return ONLY the main requirements text from the email.

REMOVE COMPLETELY:
- Headers: From/To/CC/BCC/Date/Subject (and variants)
- Greetings/openers: Hi/Hello/Dear etc.
- Closings like "Please share a quick plan + questions." if not part of requirements.
- Quoted history: "On ... wrote:", forwarded blocks, lines starting with ">"
- Disclaimers/confidential text
- Signature blocks: Regards/Thanks/Best regards/Sincerely and everything after
- Names, job titles, phone numbers, company footer lines at the end

KEEP ONLY:
- Problem statement, scope, requirements, notifications, NFRs, constraints, out-of-scope.

OUTPUT RULES:
- Output ONLY the cleaned main text.
- No JSON, no markdown, no headings, no explanations.

EMAIL_TEXT:
<<<
{email_text}
>>>
""".strip()

    payload = {
        "model": MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "stream": False,
        "options": {"temperature": 0.0},
    }

    print("\n⏳ Calling Ollama (clean-only)...", flush=True)
    r = requests.post(OLLAMA_URL, json=payload, timeout=240)
    r.raise_for_status()
    out = r.json()["message"]["content"]
    print("✅ Ollama responded.", flush=True)
    return out.strip()


# -----------------------------
# STRICT deterministic enforcement (guarantees signature removed)
# -----------------------------
SIGNATURE_CUT_RE = re.compile(
    r"(?im)^\s*(regards|best\s+regards|kind\s+regards|warm\s+regards|thanks|thank\s+you|sincerely|"
    r"yours\s+truly|yours\s+faithfully)\b.*$"
)

QUOTED_HISTORY_RE = re.compile(
    r"(?im)^\s*(on\s+.+\s+wrote:|-----original message-----|from:\s*.+|sent:\s*.+|to:\s*.+|subject:\s*.+|>+).*$"
)

# Also cut “contact footer” if it appears at end even without Regards
FOOTER_LINE_RE = re.compile(
    r"(?im)^\s*(operations manager|manager|director|ceo|cto|phone|mobile|tel|email)\b.*$"
)
PHONE_RE = re.compile(r"(?i)\+?\d[\d\s\-\(\)]{7,}\d")


def enforce_strict_email_rules(text: str) -> str:
    if not text:
        return ""
    t = text.replace("\r\n", "\n").replace("\r", "\n")

    lines = t.split("\n")
    kept: List[str] = []

    for line in lines:
        s = line.strip()
        if not s:
            kept.append("")
            continue

        if QUOTED_HISTORY_RE.match(s):
            break
        if SIGNATURE_CUT_RE.match(s):
            break
        if FOOTER_LINE_RE.match(s):
            break
        if PHONE_RE.search(s) and len(kept) > 0 and len(" ".join(kept[-3:])) < 300:
            # If phone appears near end, likely footer
            break

        kept.append(line)

    out = "\n".join(kept).strip()
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def save_cleaned_txt(out_dir: Path, cleaned: CleanedEmail) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{cleaned.doc_id}_email_text_cleaned.txt"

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
    ap = argparse.ArgumentParser(description="Strict email cleaning using Ollama + deterministic enforcement")
    ap.add_argument("--out-dir", default="output", help="Output folder for cleaned .txt files")
    ap.add_argument("--user", default="unknown", help="User id/email (for metadata)")
    args = ap.parse_args()

    raw = prompt_multiline_text()
    if not raw:
        print("❌ Empty input.")
        return

    doc_id = str(uuid.uuid4())
    warnings: List[str] = []

    normalized = normalize_email_text(raw)

    try:
        slm_out = ollama_clean_only(normalized)
    except Exception as e:
        print(f"❌ SLM cleaning failed: {e}")
        return

    final_text = enforce_strict_email_rules(slm_out)

    if not final_text:
        warnings.append("EMPTY_AFTER_PROCESSING")

    # If model returned only subject-like short text, warn
    if len(final_text.split()) < 15:
        warnings.append("OUTPUT_TOO_SHORT_MODEL_MAY_HAVE_DROPPED_REQUIREMENTS")

    cleaned = CleanedEmail(
        doc_id=doc_id,
        source_type="email_text",
        origin="INLINE_TEXT",
        file_type="text/plain",
        meta={"submitted_by": args.user},
        cleaned_text=final_text,
        warnings=warnings,
    )

    out_dir = Path(args.out_dir).expanduser().resolve()
    out_path = save_cleaned_txt(out_dir, cleaned)
    print(f"\n✅ Saved cleaned email to: {out_path}")
    if warnings:
        print(f"⚠️ Warnings: {warnings}")


if __name__ == "__main__":
    main()
