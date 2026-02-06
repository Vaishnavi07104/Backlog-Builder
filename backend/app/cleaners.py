"""
Cleaning logic: type detection, normalization, and Ollama calls.
"""
import re
from typing import Tuple
import pdfplumber
from pathlib import Path
from .ollama_client import call_ollama


# Regular expressions for detection
EMAIL_HEADERS = re.compile(r"(From:|To:|Cc:|CC:|Bcc:|BCC:|Date:|Subject:)", re.IGNORECASE)
TRANSCRIPT_TIMESTAMP = re.compile(r"\[\d{1,2}:\d{2}(?::\d{2})?\]|\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM|am|pm)")
TRANSCRIPT_SPEAKER = re.compile(r"^[A-Z][A-Za-z0-9_\-\s]{0,30}:", re.MULTILINE)


def detect_input_type(text: str) -> str:
    """
    Auto-detect if input is email, transcript, or plain.
    Returns: "email" | "transcript" | "plain"
    """
    if not text.strip():
        return "plain"

    # Check for email headers
    if EMAIL_HEADERS.search(text):
        return "email"

    # Check for transcript patterns (timestamps or speaker labels)
    if TRANSCRIPT_TIMESTAMP.search(text) or TRANSCRIPT_SPEAKER.search(text):
        return "transcript"

    return "plain"


def normalize_email_text(raw: str) -> str:
    """
    Minimal normalization for email text.
    Replicates logic from ingest-email.py.
    """
    t = (raw or "").strip()
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"[ \t]+", " ", t)

    # Headers
    header_keys = ["From:", "To:", "CC:", "Cc:", "BCC:", "Bcc:", "Date:", "Subject:"]
    for k in header_keys:
        t = re.sub(rf"\s*({re.escape(k)})\s*", r"\n\1 ", t)

    # Section markers
    section_markers = [
        "Hi Team,", "Hello,", "Hi,", "Dear Team,", "Dear Sir", "Dear Madam",
        "Scope (Phase 1):", "Scope:", "Notifications:", "Non-functional:", "Non functional:",
        "Out of scope", "Out-of-scope", "Regards,", "Thanks,", "Best regards,", "Sincerely,",
    ]
    for m in section_markers:
        t = re.sub(rf"\s*({re.escape(m)})\s*", r"\n\1\n", t)

    # Numbered items
    t = re.sub(r"\s(\d+\))\s*", r"\n\1 ", t)

    # Dash bullets
    t = re.sub(r"\s-\s*", r"\n- ", t)

    # Collapse newlines
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    t = re.sub(r"^\n+", "", t)
    return t


def normalize_transcript_text(raw: str) -> str:
    """
    Minimal normalization for transcript text.
    Replicates logic from ingest-transcript.py.
    """
    t = (raw or "").strip()
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"[ \t]+", " ", t)

    # Timestamps on their own line
    t = re.sub(r"\s(\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM|am|pm)?)\s", r"\n\1\n", t)
    t = re.sub(r"\s(\[\d{1,2}:\d{2}(?::\d{2})?\])\s", r"\n\1\n", t)

    # Speaker labels on new line
    t = re.sub(r"\s([A-Z][A-Za-z0-9_\- ]{0,30}):\s", r"\n\1: ", t)

    # Collapse excessive newlines
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    t = re.sub(r"^\n+", "", t)
    return t


def normalize_pdf_text(raw: str) -> str:
    """
    Minimal normalization for PDF extracted text.
    Replicates logic from ingest-pdf.py.
    """
    t = (raw or "").strip()
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"[ \t]+", " ", t)

    # Numbered items
    t = re.sub(r"\s(\d+\.)\s+", r"\n\1 ", t)
    t = re.sub(r"\s(\d+\))\s+", r"\n\1 ", t)

    # Dash bullets
    t = re.sub(r"\s-\s*", r"\n- ", t)

    # Collapse newlines
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    t = re.sub(r"^\n+", "", t)
    return t


def clean_email_text(email_text: str) -> str:
    """Clean email text using Ollama."""
    normalized = normalize_email_text(email_text)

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
{normalized}
>>>
""".strip()

    result = call_ollama(system, user)

    # Enforce strict rules
    result = enforce_strict_email_rules(result)
    return result


def enforce_strict_email_rules(text: str) -> str:
    """Deterministic enforcement for email cleaning."""
    if not text:
        return ""

    t = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = t.split("\n")
    kept = []

    signature_cut_re = re.compile(
        r"(?im)^\s*(regards|best\s+regards|kind\s+regards|warm\s+regards|thanks|thank\s+you|sincerely|"
        r"yours\s+truly|yours\s+faithfully)\b.*$"
    )
    quoted_history_re = re.compile(
        r"(?im)^\s*(on\s+.+\s+wrote:|-----original message-----|from:\s*.+|sent:\s*.+|to:\s*.+|subject:\s*.+|>+).*$"
    )

    for line in lines:
        s = line.strip()
        if not s:
            kept.append("")
            continue
        if quoted_history_re.match(s):
            break
        if signature_cut_re.match(s):
            break
        kept.append(line)

    result = "\n".join(kept).strip()
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()


def clean_transcript_text(transcript_text: str) -> str:
    """Clean transcript text using Ollama."""
    normalized = normalize_transcript_text(transcript_text)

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
{normalized}
>>>
""".strip()

    result = call_ollama(system, user)

    # Enforce strict rules
    result = enforce_strict_transcript_rules(result)
    return result


def enforce_strict_transcript_rules(text: str) -> str:
    """Deterministic enforcement for transcript cleaning."""
    if not text:
        return ""

    t = text.replace("\r\n", "\n").replace("\r", "\n")

    chatter_line_re = re.compile(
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

    pure_timestamp_re = re.compile(r"^\s*(\[\d{1,2}:\d{2}(?::\d{2})?\]|\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM|am|pm)?)\s*$")
    filler_only_re = re.compile(r"(?i)^\s*(um+|uh+|okay+|ok+|like|you\s+know|hmm+)\s*$")

    out_lines = []
    for line in t.split("\n"):
        s = line.strip()
        if not s:
            out_lines.append("")
            continue
        if pure_timestamp_re.match(s):
            continue
        if filler_only_re.match(s):
            continue
        if chatter_line_re.match(s):
            continue
        out_lines.append(line)

    result = "\n".join(out_lines).strip()
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()


def clean_pdf_text(extracted_text: str) -> str:
    """Clean PDF text using Ollama."""
    normalized = normalize_pdf_text(extracted_text)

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
{normalized}
>>>
""".strip()

    result = call_ollama(system, user)
    return result.strip()


def clean_plain_text(text: str) -> str:
    """Clean plain text using Ollama."""
    system = "You follow instructions exactly."
    user = f"""
TASK: Extract ONLY actionable requirements and decisions from this text.

REMOVE COMPLETELY:
- Small talk or casual conversation
- Greetings/signatures
- Unrelated chatter or off-topic content
- Fillers (um, uh, like, you know, etc.) that don't add meaning

KEEP ONLY:
- Requirements (functional and non-functional)
- Decisions made
- Action items
- Constraints and assumptions
- Open questions or blockers
- Any measurable details

OUTPUT RULES:
- Output ONLY the cleaned text.
- No JSON, no markdown, no headings, no explanations.

TEXT:
<<<
{text}
>>>
""".strip()

    result = call_ollama(system, user)
    return result.strip()


def extract_pdf_text(pdf_path: str) -> str:
    """
    Extract text from PDF using pdfplumber (native text only, no OCR).
    Returns extracted text or empty string if no text found.
    """
    try:
        pages_text = []
        with pdfplumber.open(pdf_path) as pdf:
            for idx, page in enumerate(pdf.pages, start=1):
                t = (page.extract_text() or "").strip()
                if t:
                    pages_text.append(f"--- Page {idx} ---\n{t}")

        result = "\n\n".join(pages_text).strip()
        return result
    except Exception as e:
        raise RuntimeError(f"Failed to extract PDF text: {str(e)}")


def clean_pdf_file(pdf_path: str) -> str:
    """
    Extract text from PDF and clean it using Ollama.
    """
    extracted = extract_pdf_text(pdf_path)
    if not extracted:
        raise ValueError("No text extracted from PDF (OCR not enabled yet)")
    return clean_pdf_text(extracted)
