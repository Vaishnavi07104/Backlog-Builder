from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Set, Optional

from .ollama_client import call_ollama_json, REQ_MODEL, BACKLOG_MODEL, ANALYSIS_TIMEOUT
from .schemas import Requirement


# =====================================================
# Utilities (unchanged)
# =====================================================

def _compact_text(text: str, max_chars: int = 8000) -> str:
    t = (text or "").strip()
    if len(t) <= max_chars:
        return t
    return t[:max_chars] + "\n\n[TRUNCATED]"


def _dedupe_preserve(items: List[str]) -> List[str]:
    seen = set()
    out = []
    for x in items or []:
        s = str(x or "").strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out


def _clean_open_questions(qs: Any) -> List[str]:
    if not isinstance(qs, list):
        return []
    out = []
    for q in qs:
        s = str(q or "").strip()
        if not s:
            continue
        s = re.sub(r"^[A-Za-z0-9_ \-]{1,25}:\s*", "", s).strip()
        if len(s) < 4:
            continue
        out.append(s)
    return _dedupe_preserve(out)


def _safe_epics(epics: Any) -> List[str]:
    if not isinstance(epics, list):
        return []
    cleaned = []
    for e in epics:
        s = str(e or "").strip()
        if s:
            cleaned.append(s)
    return _dedupe_preserve(cleaned)


def _default_epics_from_requirements(reqs: List[Requirement]) -> List[str]:
    text = " ".join([(r.statement or "") for r in reqs]).lower()
    tags = set()
    for r in reqs:
        for t in (r.tags or []):
            tags.add(t.lower())

    epics = []
    if "auth" in tags or "login" in text or "session" in text:
        epics.append("Authentication & Session Management")
    if "reports" in tags or "export" in text or "csv" in text or "xlsx" in text or "excel" in text:
        epics.append("Reporting & Export")
    if "performance" in tags or "search" in text or "latency" in text:
        epics.append("Search & Performance")
    if "security" in tags or "gdpr" in text or "privacy" in text:
        epics.append("Security & Compliance")

    return epics or ["General Product Improvements"]


def _ensure_acceptance_criteria(story: Dict[str, Any]) -> None:
    ac = story.get("acceptance_criteria")

    if not isinstance(ac, list) or not ac:
        story["acceptance_criteria"] = [{
            "given": "A valid user is using the system",
            "when": "They perform the described action",
            "then": "The expected result occurs"
        }]
        return

    fixed = []
    for item in ac:
        if isinstance(item, dict):
            given = str(item.get("given") or "").strip()
            when = str(item.get("when") or "").strip()
            then = str(item.get("then") or "").strip()
            if not (given and when and then):
                fixed.append({
                    "given": given or "A valid user is using the system",
                    "when": when or "They perform the described action",
                    "then": then or "The expected result occurs"
                })
            else:
                fixed.append({"given": given, "when": when, "then": then})
        else:
            s = str(item or "").strip()
            if not s:
                continue
            fixed.append({
                "given": "A valid user is using the system",
                "when": s,
                "then": "The expected result occurs"
            })

    if not fixed:
        fixed = [{
            "given": "A valid user is using the system",
            "when": "They perform the described action",
            "then": "The expected result occurs"
        }]

    story["acceptance_criteria"] = fixed


def _fix_story(story: Dict[str, Any], epics: List[str], req_map: Dict[str, Requirement], idx: int) -> Dict[str, Any]:
    sid = str(story.get("story_id") or "").strip()
    if not sid:
        story["story_id"] = f"US{idx}"

    epic_val = str(story.get("epic") or "").strip()
    if not epic_val or epic_val.lower() == "null" or (epics and epic_val not in epics):
        story["epic"] = epics[0] if epics else "General Product Improvements"

    desc = str(story.get("description") or "").strip()
    if desc in {"", "...", "…"}:
        lr = story.get("linked_requirements")
        rid = lr[0] if isinstance(lr, list) and lr else None
        r = req_map.get(rid) if rid else None
        story["description"] = (
            f"Implement: {r.statement}. Ensure behavior is testable and aligns with constraints."
            if r else
            "Implement the requested capability with clear, testable behavior."
        )

    lr = story.get("linked_requirements")
    if not isinstance(lr, list):
        story["linked_requirements"] = []

    if not story["linked_requirements"] and req_map:
        text = ((story.get("user_story") or "") + " " + (story.get("description") or "")).lower()
        for rid, r in req_map.items():
            if r.statement and r.statement.lower()[:20] in text:
                story["linked_requirements"] = [rid]
                break

    _ensure_acceptance_criteria(story)

    pr = str(story.get("priority") or "Should").strip()
    if pr not in {"Must", "Should", "Could"}:
        story["priority"] = "Should"

    return story


def _covered_req_ids(stories: List[Dict[str, Any]]) -> Set[str]:
    covered: Set[str] = set()
    for s in stories or []:
        lr = s.get("linked_requirements")
        if isinstance(lr, list):
            for rid in lr:
                if rid:
                    covered.add(str(rid).strip())
    return covered


def _infer_epic_for_req(epics: List[str], r: Requirement) -> str:
    text = (r.statement or "").lower()
    for e in epics or []:
        el = e.lower()
        if ("auth" in el or "session" in el) and ("login" in text or "session" in text or "auth" in text):
            return e
        if ("export" in el or "report" in el) and ("export" in text or "report" in text or "xlsx" in text or "excel" in text):
            return e
        if ("search" in el or "performance" in el) and ("search" in text or "latency" in text or "performance" in text or "seconds" in text):
            return e
        if ("security" in el or "compliance" in el) and ("security" in text or "privacy" in text or "gdpr" in text):
            return e
    return epics[0] if epics else "General Product Improvements"


def _fallback_story_from_req(epics: List[str], r: Requirement, idx: int) -> Dict[str, Any]:
    epic = _infer_epic_for_req(epics, r)
    story = {
        "story_id": f"US{idx}",
        "epic": epic,
        "user_story": f"As a user, I want {r.statement.lower()} so that the requirement is fulfilled.",
        "description": f"Implement: {r.statement}. Ensure behavior is testable and meets any constraints.",
        "acceptance_criteria": [
            {
                "given": "A valid user is using the system",
                "when": f"The user performs the action related to: {r.statement}",
                "then": "The system behaves as required"
            }
        ],
        "priority": "Should" if r.type == "nonfunctional" else "Must",
        "linked_requirements": [r.req_id],
    }
    _ensure_acceptance_criteria(story)
    return story


# =====================================================
# Requirement extraction (UNCHANGED)
# =====================================================

def extract_requirements(cleaned_text: str, source_type: str) -> Dict[str, Any]:
    system = "You are a precise business analyst. Return valid JSON only."

    user = f"""
Extract atomic product requirements from cleaned {source_type} text.

STRICT RULES:
- Output MUST be valid JSON only. No markdown, no extra text.
- Do NOT invent requirements.
- Each requirement MUST include source_snippet copied EXACTLY from the text.
- If you cannot copy an exact snippet from the text, DO NOT create that requirement.
- Max 15 requirements.
- If unclear, add to open_questions.
- "type" MUST be EXACTLY one of:
  ["functional","nonfunctional","constraint","out_of_scope","open_question"]

Return JSON exactly:
{{
  "requirements": [
    {{
      "req_id": "R1",
      "type": "functional",
      "statement": "...",
      "source_snippet": "...",
      "tags": ["auth","roles","notifications","reports","performance","security","integrations","ui"],
      "confidence": "low | medium | high"
    }}
  ],
  "open_questions": ["..."]
}}

CLEANED_TEXT:
<<<
{_compact_text(cleaned_text)}
>>>
""".strip()

    data = call_ollama_json(
        system,
        user,
        model=REQ_MODEL,
        temperature=0.0,
        num_ctx=2048,
        num_predict=1200,
        timeout=ANALYSIS_TIMEOUT,
    )

    reqs = data.get("requirements", [])
    oq = data.get("open_questions", []) or []
    if not isinstance(reqs, list):
        reqs = []

    valid = []
    for r in reqs:
        if not isinstance(r, dict):
            continue
        snip = str(r.get("source_snippet") or "").strip()
        stmt = str(r.get("statement") or "").strip()
        if not stmt or not snip:
            continue
        if snip not in cleaned_text:
            oq.append(f"Requirement dropped because source_snippet was not found in text: {stmt[:80]}")
            continue
        valid.append(r)

    data["requirements"] = valid
    data["open_questions"] = _clean_open_questions(oq)
    return data


# =====================================================
# Backlog generation (UNCHANGED)
# =====================================================

def _generate_epics(reqs: List[Requirement]) -> List[str]:
    system = "You are a senior product owner. Return valid JSON only."
    req_lines = [f"{r.req_id}: {r.statement}" for r in reqs[:12]]
    req_text = "\n".join(req_lines).strip()

    user = f"""
Create 2-6 NON-EMPTY epics to group these requirements.

STRICT RULES:
- Output MUST be valid JSON only.
- Do NOT output empty strings.
- No markdown.

Output JSON exactly:
{{"epics": ["Epic 1","Epic 2"]}}

REQUIREMENTS:
<<<
{req_text}
>>>
""".strip()

    try:
        data = call_ollama_json(
            system,
            user,
            model=BACKLOG_MODEL,
            temperature=0.0,
            num_ctx=1536,
            num_predict=400,
            timeout=ANALYSIS_TIMEOUT,
        )
        epics = _safe_epics(data.get("epics", []))
        if epics:
            return epics
    except Exception:
        pass

    return _default_epics_from_requirements(reqs)


def _generate_stories(reqs: List[Requirement], epics: List[str]) -> Dict[str, Any]:
    system = "You are a senior product owner. Return valid JSON only."

    req_lines = []
    for r in reqs[:12]:
        tags = ", ".join(r.tags or [])
        req_lines.append(f"{r.req_id} [{r.type}] {r.statement} (tags: {tags})")
    req_text = "\n".join(req_lines).strip()

    user = f"""
Convert these requirements into a product backlog.

STRICT RULES:
- Output MUST be valid JSON only. No markdown, no extra text.
- Do NOT invent new scope (only use provided requirements).
- You MUST cover EVERY requirement req_id (R1..Rn).
- For EACH req_id, create at least 1 user story linked to that req_id.
- linked_requirements MUST include the req_id(s) the story is based on.
- epic MUST be one of these: {epics}
- Do NOT output epic: null.
- description MUST be 1-2 real sentences (no "...").
- Acceptance criteria MUST be testable and written as Given/When/Then objects.
- Return at most 10 user stories.
- Do NOT add extra keys.
- Output MUST be MINIFIED JSON (no newlines).

Return JSON exactly:
{{
  "epics": ["{epics[0] if epics else "General Product Improvements"}"],
  "user_stories": [
    {{
      "story_id": "US1",
      "epic": "{epics[0] if epics else "General Product Improvements"}",
      "user_story": "As a <role>, I want <capability> so that <benefit>",
      "description": "1-2 sentences",
      "acceptance_criteria": [
        {{"given": "...", "when": "...", "then": "..."}}
      ],
      "priority": "Must | Should | Could",
      "linked_requirements": ["R1"]
    }}
  ],
  "open_questions": ["..."]
}}

REQUIREMENTS:
<<<
{req_text}
>>>
""".strip()

    return call_ollama_json(
        system,
        user,
        model=BACKLOG_MODEL,
        temperature=0.1,
        num_ctx=2048,
        num_predict=1800,           # was 1200
        timeout=ANALYSIS_TIMEOUT,
        retry_if_truncated=True,    # ✅
        retry_num_predict=3200,     # ✅
    )


# =====================================================
# ✅ FAST EDIT HELPERS (NEW)
# =====================================================

def _index_stories(backlog: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    idx = {}
    for s in (backlog.get("user_stories", []) or []):
        if isinstance(s, dict) and s.get("story_id"):
            idx[str(s["story_id"]).strip()] = s
    return idx


def _story_summaries(backlog: Dict[str, Any], limit: int = 12) -> str:
    out = []
    for s in (backlog.get("user_stories", []) or [])[:limit]:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("story_id") or "").strip()
        epic = str(s.get("epic") or "").strip()
        us = str(s.get("user_story") or "").strip()
        out.append(f"{sid} [{epic}] {us}")
    return "\n".join(out).strip()


def _parse_target_story_ids(instruction: str) -> List[str]:
    """
    Extracts story ids like US1, US2 from instruction.
    """
    ins = instruction or ""
    ids = re.findall(r"\bUS\d+\b", ins, flags=re.IGNORECASE)
    # normalize to uppercase
    return _dedupe_preserve([x.upper() for x in ids])


def _is_add_ac_all(instruction: str) -> bool:
    ins = (instruction or "").strip().lower()
    if "acceptance" not in ins and "criteria" not in ins and "ac" not in ins:
        return False
    # every/all user stories
    if ("add" in ins or "increase" in ins or "more" in ins) and ("every" in ins or "all" in ins) and ("user story" in ins or "stories" in ins):
        return True
    if ("add" in ins) and ("ac" in ins) and ("all" in ins):
        return True
    return False


def _append_generic_ac(story: Dict[str, Any], how_many: int = 2) -> None:
    _ensure_acceptance_criteria(story)
    ac = story.get("acceptance_criteria") or []
    if not isinstance(ac, list):
        ac = []
        story["acceptance_criteria"] = ac

    extras = [
        {
            "given": "A valid user is using the system",
            "when": "They perform the described workflow with valid inputs",
            "then": "The system completes successfully without errors"
        },
        {
            "given": "A valid user is using the system",
            "when": "They provide invalid or missing inputs",
            "then": "The system shows a clear validation message and prevents completion"
        },
        {
            "given": "A valid user is using the system",
            "when": "A recoverable failure occurs during the workflow",
            "then": "The user is informed and no partial/incorrect changes are committed"
        },
        {
            "given": "A valid user has permission to perform the action",
            "when": "They execute the action described in the story",
            "then": "The action outcome is visible and the event is logged (if applicable)"
        },
    ]

    existing = set()
    for x in ac:
        if isinstance(x, dict):
            existing.add((x.get("given"), x.get("when"), x.get("then")))

    added = 0
    for item in extras:
        tup = (item["given"], item["when"], item["then"])
        if tup in existing:
            continue
        ac.append(item)
        existing.add(tup)
        added += 1
        if added >= how_many:
            break

    story["acceptance_criteria"] = ac


def _add_ac_to_all_stories(backlog: Dict[str, Any], how_many_each: int = 2) -> Dict[str, Any]:
    out = dict(backlog or {})
    stories = out.get("user_stories", [])
    if not isinstance(stories, list):
        stories = []
    for s in stories:
        if isinstance(s, dict):
            _append_generic_ac(s, how_many_each)
    out["user_stories"] = stories
    return out


def _add_ac_to_specific_stories(backlog: Dict[str, Any], story_ids: List[str], how_many_each: int = 2) -> Dict[str, Any]:
    out = dict(backlog or {})
    idx = _index_stories(out)
    for sid in story_ids:
        s = idx.get(sid)
        if isinstance(s, dict):
            _append_generic_ac(s, how_many_each)
    return out


def _merge_open_questions(existing: Any, extra: Any) -> List[str]:
    e = existing if isinstance(existing, list) else []
    x = extra if isinstance(extra, list) else []
    return _clean_open_questions(list(dict.fromkeys((e or []) + (x or []))))


def _detect_edit_mode(instruction: str) -> str:
    ins = (instruction or "").lower()
    if "acceptance" in ins or "criteria" in ins or "acceptance_criteria" in ins or re.search(r"\bac\b", ins):
        return "ac"
    if "add" in ins and ("user story" in ins or "user stories" in ins or "stories" in ins):
        return "add_stories"
    if any(x in ins for x in ["update", "modify", "edit", "change", "rewrite", "rename"]):
        return "patch"
    # default
    return "patch"


# =====================================================
# ✅ FAST update_backlog (NEW) – minimal SLM outputs
# =====================================================

def update_backlog(existing_backlog: Dict[str, Any], instruction: str, extra_cleaned_text: str = "") -> Dict[str, Any]:
    """
    Fast updates:
    - Deterministic AC adds when possible (no model -> instant).
    - For add stories / patch stories: ask SLM for delta JSON only, then merge locally.
    """
    existing_backlog = existing_backlog or {}
    instruction = (instruction or "").strip()
    if not instruction:
        return existing_backlog

    # normalize base
    existing_backlog["epics"] = _safe_epics(existing_backlog.get("epics", [])) or ["General Product Improvements"]
    if not isinstance(existing_backlog.get("user_stories", []), list):
        existing_backlog["user_stories"] = []
    if not isinstance(existing_backlog.get("open_questions", []), list):
        existing_backlog["open_questions"] = []

    epics = existing_backlog["epics"]

    # ------------------------------------------------------------
    # ✅ 1) FAST deterministic acceptance-criteria updates (NO MODEL)
    # ------------------------------------------------------------
    if _is_add_ac_all(instruction):
        updated = _add_ac_to_all_stories(existing_backlog, how_many_each=2)
        # re-fix stories
        req_map: Dict[str, Requirement] = {}
        fixed = []
        for i, s in enumerate(updated.get("user_stories", []) or [], start=1):
            if isinstance(s, dict):
                fixed.append(_fix_story(s, epics, req_map, i))
        updated["user_stories"] = fixed
        updated["open_questions"] = _clean_open_questions(updated.get("open_questions", []))
        updated["epics"] = epics
        return updated

    # If instruction targets specific story IDs, apply deterministic AC quickly
    # Example: "add more acceptance criteria for US2 and US3"
    mode = _detect_edit_mode(instruction)
    target_story_ids = _parse_target_story_ids(instruction)

    if mode == "ac" and target_story_ids:
        updated = _add_ac_to_specific_stories(existing_backlog, target_story_ids, how_many_each=2)
        req_map: Dict[str, Requirement] = {}
        fixed = []
        for i, s in enumerate(updated.get("user_stories", []) or [], start=1):
            if isinstance(s, dict):
                fixed.append(_fix_story(s, epics, req_map, i))
        updated["user_stories"] = fixed
        updated["open_questions"] = _clean_open_questions(updated.get("open_questions", []))
        updated["epics"] = epics
        return updated

    # ------------------------------------------------------------
    # ✅ 2) SLM delta: add ONLY new user stories (fast + low JSON failure)
    # ------------------------------------------------------------
        if mode == "add_stories":
            system = "You are a senior product owner. Output valid JSON only."

            summary = _story_summaries(existing_backlog, limit=12)

        

    # ------------------------------------------------------------
    # ✅ 3) SLM delta: patch specific story fields (fast)
    # ------------------------------------------------------------
    system = "You are a senior product owner. Output valid JSON only."

    summary = _story_summaries(existing_backlog, limit=15)
    user = f"""
Apply edits to existing user stories (PATCH mode).

STRICT RULES:
- Output MUST be valid JSON only.
- Do NOT return the full backlog.
- Return only operations ("ops").
- You may update: user_story, description, priority, epic.
- epic MUST be one of: {epics}
- Do not invent unrelated scope.

Return JSON exactly:
{{
  "ops": [
    {{
      "op": "update_story",
      "story_id": "US1",
      "fields": {{
        "user_story": "optional",
        "description": "optional",
        "priority": "Must|Should|Could",
        "epic": "optional"
      }}
    }}
  ],
  "open_questions": ["..."]
}}

EXISTING_STORIES (summary):
<<<
{summary}
>>>

INSTRUCTION:
<<<
{instruction}
>>>

EXTRA_CONTEXT (optional):
<<<
{_compact_text(extra_cleaned_text, 2500)}
>>>
""".strip()

    delta = call_ollama_json(
        system,
        user,
        model=BACKLOG_MODEL,
        temperature=0.1,
        num_ctx=2048,
        num_predict=650,   # ✅ small output
        timeout=ANALYSIS_TIMEOUT,
    )

    ops = delta.get("ops", [])
    if not isinstance(ops, list):
        ops = []

    idx = _index_stories(existing_backlog)
    for op in ops:
        if not isinstance(op, dict):
            continue
        if op.get("op") != "update_story":
            continue
        sid = str(op.get("story_id") or "").strip().upper()
        fields = op.get("fields", {})
        if sid not in idx or not isinstance(fields, dict):
            continue
        story = idx[sid]
        for k in ("user_story", "description", "priority", "epic"):
            if k in fields and fields[k] is not None:
                story[k] = fields[k]

    # re-fix stories (keeps your UI consistent)
    req_map: Dict[str, Requirement] = {}
    fixed = []
    for i, s in enumerate(existing_backlog.get("user_stories", []) or [], start=1):
        if isinstance(s, dict):
            fixed.append(_fix_story(s, epics, req_map, i))
    existing_backlog["user_stories"] = fixed

    existing_backlog["open_questions"] = _merge_open_questions(existing_backlog.get("open_questions", []), delta.get("open_questions", []))
    existing_backlog["epics"] = epics
    return existing_backlog


# =====================================================
# Backlog generate (UNCHANGED)
# =====================================================

def generate_backlog(requirements: List[Requirement]) -> Dict[str, Any]:
    reqs = (requirements or [])[:12]

    epics = _generate_epics(reqs)

    data = _generate_stories(reqs, epics)
    data["epics"] = epics

    stories = data.get("user_stories", [])
    if not isinstance(stories, list):
        stories = []

    req_map = {r.req_id: r for r in reqs if r.req_id}

    fixed: List[Dict[str, Any]] = []
    for i, s in enumerate(stories, start=1):
        if not isinstance(s, dict):
            continue
        fixed.append(_fix_story(s, epics, req_map, i))

    covered = _covered_req_ids(fixed)
    missing = [r for r in reqs if r.req_id and r.req_id not in covered]

    next_idx = len(fixed) + 1
    for r in missing:
        if len(fixed) >= 10:
            break
        fixed.append(_fallback_story_from_req(epics, r, next_idx))
        next_idx += 1

    data["user_stories"] = fixed
    data["open_questions"] = _clean_open_questions(data.get("open_questions", []))
    return data
