"""Prescription records, review and schedule activation (synthetic demo).

Flow: prescription (demo or uploaded file) -> candidate lines reviewed by the patient ->
plan (additions / updates / discontinuations / unchanged / blockers) -> explicit activation.

Safety rules enforced here:
- Text-based PDFs are read locally (documents.py) and parsed deterministically (rx_extract.py) into
  CANDIDATE lines. Candidates never change the schedule: each needs the patient's decision, and the
  whole plan needs explicit confirmation. Images have no OCR: the patient types the lines in.
- Missing name, strength or time is never filled in; it blocks activation.
- Patient confirmation is recorded as 'patient_confirmed', never as clinician verification.
- Activation needs explicit confirmation plus the current plan token, runs in one locked
  transaction, and is idempotent (a repeated submission returns the stored result).
- An active medicine that a prescription does not mention is never discontinued.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import unicodedata
import uuid
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

import documents
import rx_extract
import schedule


def _max_upload_bytes() -> int:
    try:
        mb = float(os.getenv("AARA_MAX_UPLOAD_MB", "10"))
    except ValueError:
        mb = 10.0
    return int(min(max(mb, 1.0), 20.0) * 1024 * 1024)


MAX_UPLOAD_BYTES = _max_upload_bytes()
SAMPLE_PDF = Path(__file__).resolve().parent / "fixtures" / "synthetic_prescription.pdf"
SAMPLE_NAME = "synthetic_prescription.pdf"
ALLOWED_TYPES = {  # extension -> (content types accepted, magic-byte prefixes)
    "pdf": ({"application/pdf"}, (b"%PDF-",)),
    "png": ({"image/png"}, (b"\x89PNG\r\n\x1a\n",)),
    "jpg": ({"image/jpeg", "image/jpg"}, (b"\xff\xd8\xff",)),
    "jpeg": ({"image/jpeg", "image/jpg"}, (b"\xff\xd8\xff",)),
}
STORED_TYPE = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg"}
REQUIRED = ("name", "strength", "time")
# Candidate fields shown for review. Schedule fields (schedule.FIELDS) are a subset plus translations.
DETAIL_FIELDS = ("generic_name", "formulation", "dose", "route", "frequency", "timing", "duration")
EDITABLE = ("name", "strength", "time", "instruction") + DETAIL_FIELDS
# Review flags that must be resolved (by correcting the line, or rejecting it) before activation.
BLOCKING_FLAGS = ("timing_illegible", "multiple_times", "frequency_time_conflict", "identity_uncertain", "unreadable_time")

DEMO_PRESCRIPTION = {
    "title": "Synthetic demo prescription",
    "prescribedDate": "2026-11-27",
    "clinicianName": "Dr. Anitha Krishnan (synthetic)",
    "clinicianRegistration": None,
    "items": [
        {"action": "update", "target": "metformin", "name": "Metformin", "strength": "500 mg", "time": "20:30",
         "instruction": "After dinner", "instruction_ta": "இரவு உணவுக்குப் பிறகு எடுத்துக்கொள்ளுங்கள்.",
         "instruction_hi": "रात के खाने के बाद लीजिए।",
         "source": "Synthetic demo prescription, line 1: Metformin 500 mg, after dinner (20:30)"},
        {"action": "add", "target": None, "name": "Vitamin D3", "name_ta": "வைட்டமின் டி3", "name_hi": "विटामिन डी3",
         "strength": "1000 IU", "time": "09:00", "instruction": "After breakfast",
         "instruction_ta": "காலை உணவுக்குப் பிறகு எடுத்துக்கொள்ளுங்கள்.", "instruction_hi": "सुबह के नाश्ते के बाद लीजिए।",
         "source": "Synthetic demo prescription, line 2: Vitamin D3 1000 IU, after breakfast (09:00)"},
        {"action": "add", "target": None, "name": "Pantoprazole", "strength": "40 mg", "time": None, "instruction": None,
         "source": "Synthetic demo prescription, line 3: Pantoprazole 40 mg (timing not legible on the synthetic document)"},
        {"action": "discontinue", "target": "atorvastatin", "name": "Atorvastatin", "strength": "10 mg", "time": None, "instruction": None,
         "source": "Synthetic demo prescription, line 4: Atorvastatin 10 mg marked 'stop'"},
    ],
}


def _ensure_columns(conn, table, columns):
    """Backward-compatible migration: add columns missing from an existing database (never drops or rewrites data)."""
    have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    for name, decl in columns.items():
        if name not in have:
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
            except sqlite3.OperationalError as exc:  # a concurrent first request added it already
                if "duplicate column" not in str(exc).lower():
                    raise


def create_tables(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS prescriptions (id TEXT PRIMARY KEY, patient_id TEXT NOT NULL, title TEXT NOT NULL, "
                 "kind TEXT NOT NULL, prescribed_date TEXT, clinician_name TEXT, clinician_registration TEXT, status TEXT NOT NULL, "
                 "verification TEXT NOT NULL, file_name TEXT, stored_name TEXT, content_type TEXT, size_bytes INTEGER, sha256 TEXT, "
                 "created_at TEXT NOT NULL, updated_at TEXT NOT NULL, activated_at TEXT, activation TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS prescription_items (id TEXT PRIMARY KEY, prescription_id TEXT NOT NULL, position INTEGER NOT NULL, "
                 "action TEXT NOT NULL, target_medicine_id TEXT, name TEXT, name_ta TEXT, name_hi TEXT, strength TEXT, time TEXT, "
                 "instruction TEXT, instruction_ta TEXT, instruction_hi TEXT, source_text TEXT NOT NULL, origin TEXT NOT NULL, "
                 "decision TEXT NOT NULL DEFAULT 'pending', corrected INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL)")
    # Sprint 2 (additive): extraction status and provenance.
    _ensure_columns(conn, "prescriptions", {"extraction_status": "TEXT", "extraction_method": "TEXT", "extraction_reason": "TEXT",
                                            "extraction_message": "TEXT", "page_count": "INTEGER"})
    _ensure_columns(conn, "prescription_items", {**{f: "TEXT" for f in DETAIL_FIELDS}, "source_page": "INTEGER", "flags": "TEXT",
                                                 "extracted": "TEXT"})
    # The original extracted text, kept separately from the reviewed lines.
    conn.execute("CREATE TABLE IF NOT EXISTS prescription_pages (prescription_id TEXT NOT NULL, page INTEGER NOT NULL, text TEXT NOT NULL, "
                 "PRIMARY KEY (prescription_id, page))")
    conn.execute("CREATE TABLE IF NOT EXISTS prescription_events (id INTEGER PRIMARY KEY AUTOINCREMENT, prescription_id TEXT NOT NULL, "
                 "kind TEXT NOT NULL, detail TEXT, at TEXT NOT NULL)")


def record_event(conn, rx_id, kind, detail, now_iso):
    conn.execute("INSERT INTO prescription_events (prescription_id, kind, detail, at) VALUES (?,?,?,?)",
                 (rx_id, kind, json.dumps(detail, ensure_ascii=False) if detail is not None else None, now_iso))


def events(conn, rx_id):
    rows = conn.execute("SELECT kind, detail, at FROM prescription_events WHERE prescription_id=? ORDER BY id", (rx_id,)).fetchall()
    return [{"kind": r[0], "detail": json.loads(r[1]) if r[1] else None, "at": r[2]} for r in rows]


class RxError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


# --------------------------------------------------------------------------
# Upload validation and storage
# --------------------------------------------------------------------------

def safe_display_name(name: str) -> str:
    """For display only (never used as a path): basename, no control characters, bounded length."""
    name = unicodedata.normalize("NFC", name or "").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip() or "prescription"
    return name[:120]


def validate_upload(filename: str, content_type: str, data: bytes) -> str:
    """Return the normalised extension, or raise RxError."""
    ext = safe_display_name(filename).rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_TYPES:
        raise RxError(415, "Only PDF, JPG and PNG prescription files are accepted")
    types, magic = ALLOWED_TYPES[ext]
    if (content_type or "").split(";")[0].strip().lower() not in types:
        raise RxError(415, f"File type does not match the .{ext} extension")
    if not data:
        raise RxError(422, "The file is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise RxError(413, f"The file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
    if not any(data.startswith(m) for m in magic):
        raise RxError(415, f"The file content is not a valid {ext.upper()} document")
    return ext


def store_file(upload_dir: Path, ext: str, data: bytes) -> str:
    """Random server-side name; the patient's file name never becomes part of a path."""
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex}.{ext}"
    path = upload_dir / stored
    path.write_bytes(data)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return stored


def file_path(upload_dir: Path, stored_name: str) -> Optional[Path]:
    if not stored_name or not re.fullmatch(r"[0-9a-f]{32}\.(?:pdf|png|jpe?g)", stored_name):
        return None
    path = (upload_dir / stored_name).resolve()
    return path if path.parent == upload_dir.resolve() and path.is_file() else None


# --------------------------------------------------------------------------
# Records
# --------------------------------------------------------------------------

def _rx_row(conn, rx_id, patient_id):
    cur = conn.execute("SELECT * FROM prescriptions WHERE id=? AND patient_id=?", (rx_id, patient_id))
    cols = [c[0] for c in cur.description]
    row = cur.fetchone()
    return dict(zip(cols, row)) if row else None


def _items(conn, rx_id):
    cur = conn.execute("SELECT * FROM prescription_items WHERE prescription_id=? ORDER BY position", (rx_id,))
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def create(conn, patient_id, now_iso, *, title, kind, prescribed_date=None, clinician_name=None, clinician_registration=None,
           file_meta=None, items=(), extraction_status=None):
    rx_id = f"rx-{uuid.uuid4().hex[:12]}"
    fm = file_meta or {}
    conn.execute("INSERT INTO prescriptions (id, patient_id, title, kind, prescribed_date, clinician_name, clinician_registration, status, "
                 "verification, file_name, stored_name, content_type, size_bytes, sha256, created_at, updated_at, extraction_status) "
                 "VALUES (?,?,?,?,?,?,?, 'draft', 'unverified', ?,?,?,?,?,?,?,?)",
                 (rx_id, patient_id, title, kind, prescribed_date, clinician_name, clinician_registration, fm.get("file_name"),
                  fm.get("stored_name"), fm.get("content_type"), fm.get("size_bytes"), fm.get("sha256"), now_iso, now_iso,
                  extraction_status))
    for pos, item in enumerate(items):
        _insert_item(conn, rx_id, pos, item, origin="demo_candidate", now_iso=now_iso)
    record_event(conn, rx_id, "created", {"kind": kind, "file": fm.get("file_name")}, now_iso)
    return rx_id


def _insert_item(conn, rx_id, pos, item, origin, now_iso):
    item_id = f"item-{uuid.uuid4().hex[:10]}"
    extracted = item.get("extracted")
    conn.execute("INSERT INTO prescription_items (id, prescription_id, position, action, target_medicine_id, name, name_ta, name_hi, strength, "
                 "time, instruction, instruction_ta, instruction_hi, source_text, origin, decision, corrected, updated_at, "
                 "generic_name, formulation, dose, route, frequency, timing, duration, source_page, flags, extracted) "
                 "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'pending', 0, ?, ?,?,?,?,?,?,?,?,?,?)",
                 (item_id, rx_id, pos, item["action"], item.get("target"), item.get("name"), item.get("name_ta"), item.get("name_hi"),
                  item.get("strength"), item.get("time"), item.get("instruction"), item.get("instruction_ta"), item.get("instruction_hi"),
                  item["source"], origin, now_iso, *(item.get(f) for f in DETAIL_FIELDS), item.get("source_page"),
                  json.dumps(item.get("flags") or []), json.dumps(extracted, ensure_ascii=False) if extracted else None))
    return item_id


def create_demo(conn, patient_id, now_iso):
    """The legacy predefined demo (fixed candidate lines, no document). The UI now uses the sample PDF instead."""
    row = conn.execute("SELECT id FROM prescriptions WHERE patient_id=? AND kind='demo' AND status='draft' ORDER BY created_at DESC LIMIT 1",
                       (patient_id,)).fetchone()
    if row:
        return row[0], False
    d = DEMO_PRESCRIPTION
    return create(conn, patient_id, now_iso, title=d["title"], kind="demo", prescribed_date=d["prescribedDate"],
                  clinician_name=d["clinicianName"], clinician_registration=d["clinicianRegistration"], items=d["items"]), True


# --------------------------------------------------------------------------
# Document ingestion: extracted text -> candidate lines (never applied automatically)
# --------------------------------------------------------------------------

def _match_medicine(name, generic, active):
    """Exact (case/space-insensitive) match on the recorded name or an explicitly printed generic name.
    A partial overlap (e.g. 'Metformin SR' vs 'Metformin') is ambiguous and is left for the patient to resolve."""
    keys = {_norm(name), _norm(generic)} - {""}
    exact = [m for m in active if _norm(m["name"]) in keys]
    if len(exact) == 1:
        return exact[0], False
    partial = [m for m in active if any(k and (_norm(m["name"]) in k.split() or k in _norm(m["name"]).split()) for k in keys)]
    return None, bool(exact or partial)


def candidate_items(extraction: rx_extract.Extraction, active):
    """Turn parsed candidates into review lines. Only explicitly printed values are used; identity is matched
    exactly, and a medicine missing from the document is not mentioned at all (so it can never be discontinued)."""
    out = []
    for c in extraction.candidates:
        matched, ambiguous = _match_medicine(c.name, c.generic_name, active)
        flags = list(c.flags)
        if ambiguous:
            flags.append("identity_uncertain")
        if c.stop:
            action = "discontinue"
        elif matched or ambiguous:
            action = "update"
        else:
            action = "add"
        values = {f: getattr(c, f) for f in ("name", "strength", "time", "instruction") + DETAIL_FIELDS}
        out.append({"action": action, "target": matched["id"] if matched else None, **values,
                    "source": c.original_text, "source_page": c.source_page, "flags": flags,
                    "extracted": {**values, "missing": c.missing() if not c.stop else []}})
    return out


def create_from_document(conn, patient_id, now_iso, *, title, kind, file_meta, result: documents.ExtractionResult,
                         prescribed_date=None, clinician_name=None, clinician_registration=None):
    """Store the document's extracted text separately, then add parsed candidate lines (all pending)."""
    rx_id = create(conn, patient_id, now_iso, title=title, kind=kind, prescribed_date=prescribed_date, clinician_name=clinician_name,
                   clinician_registration=clinician_registration, file_meta=file_meta, extraction_status=documents.PROCESSING)
    status, reason, message = result.status, result.reason, result.message
    for page_no, text in enumerate(result.pages, start=1):
        conn.execute("INSERT INTO prescription_pages (prescription_id, page, text) VALUES (?,?,?)", (rx_id, page_no, text))
    count = 0
    if result.status == documents.EXTRACTED:
        parsed = rx_extract.parse(result.pages)
        items = candidate_items(parsed, schedule.medicines(conn, patient_id))
        for pos, item in enumerate(items):
            _insert_item(conn, rx_id, pos, item, origin="extracted", now_iso=now_iso)
        count = len(items)
        # Header values are used only when printed and only if the patient did not type their own.
        conn.execute("UPDATE prescriptions SET prescribed_date=COALESCE(prescribed_date, ?), clinician_name=COALESCE(clinician_name, ?) "
                     "WHERE id=?", (parsed.prescribed_date, parsed.prescriber, rx_id))
        if not items:
            status, reason = documents.NEEDS_MANUAL, "no_medicines_found"
            message = "Aara read the text but found no medicine lines it could recognise. Please type the lines in yourself."
    conn.execute("UPDATE prescriptions SET extraction_status=?, extraction_method=?, extraction_reason=?, extraction_message=?, page_count=? "
                 "WHERE id=?", (status, result.method, reason, message, result.page_count, rx_id))
    record_event(conn, rx_id, "extraction", {"status": status, "method": result.method, "reason": reason, "pages": result.page_count,
                                            "candidates": count}, now_iso)
    return rx_id


def sample_bytes() -> bytes:
    return SAMPLE_PDF.read_bytes()


_SAMPLE_CACHE: dict = {}


def sample_result(data: bytes) -> documents.ExtractionResult:
    """The bundled sample is constant: parse it once per process (keyed by content hash) instead of on every request."""
    key = hashlib.sha256(data).hexdigest()
    if key not in _SAMPLE_CACHE:
        result = documents.extract(data, "application/pdf")
        if result.status == documents.EXTRACTED:
            _SAMPLE_CACHE.clear()
            _SAMPLE_CACHE[key] = result
        return result
    return _SAMPLE_CACHE[key]


def pages(conn, rx_id):
    return [{"page": r[0], "text": r[1]} for r in
            conn.execute("SELECT page, text FROM prescription_pages WHERE prescription_id=? ORDER BY page", (rx_id,))]


def list_all(conn, patient_id):
    cur = conn.execute("SELECT id FROM prescriptions WHERE patient_id=? ORDER BY created_at DESC, id", (patient_id,))
    return [summary(conn, r[0], patient_id) for r in cur.fetchall()]


def _public_rx(rx):
    has_file = bool(rx["stored_name"]) or rx["kind"] == "sample"
    return {"id": rx["id"], "title": rx["title"], "kind": rx["kind"], "synthetic": rx["kind"] in ("demo", "sample"),
            "prescribedDate": rx["prescribed_date"], "clinicianName": rx["clinician_name"], "clinicianRegistration": rx["clinician_registration"],
            "status": rx["status"], "verification": rx["verification"],
            "file": {"name": rx["file_name"], "contentType": rx["content_type"], "sizeBytes": rx["size_bytes"]} if has_file else None,
            "extraction": {"status": documents.CONFIRMED if rx["status"] == "activated" and rx.get("extraction_status") else rx.get("extraction_status"),
                           "method": rx.get("extraction_method"), "reason": rx.get("extraction_reason"),
                           "message": rx.get("extraction_message"), "pageCount": rx.get("page_count")},
            "createdAt": rx["created_at"], "updatedAt": rx["updated_at"], "activatedAt": rx["activated_at"]}


def _public_item(i):
    missing = [f for f in REQUIRED if not i[f]] if i["action"] != "discontinue" else []
    extracted = json.loads(i["extracted"]) if i.get("extracted") else None
    corrected_fields = [f for f in EDITABLE if extracted is not None and (extracted.get(f) or None) != (i.get(f) or None)]
    flags = json.loads(i["flags"]) if i.get("flags") else []
    return {"id": i["id"], "action": i["action"], "targetMedicineId": i["target_medicine_id"],
            **{k: i[k] for k in ("name", "name_ta", "name_hi", "strength", "time", "instruction", "instruction_ta", "instruction_hi")},
            **{_camel(f): i.get(f) for f in DETAIL_FIELDS},
            "source": i["source_text"], "sourcePage": i.get("source_page"), "origin": i["origin"], "decision": i["decision"],
            "corrected": bool(i["corrected"]), "correctedFields": corrected_fields, "extracted": extracted,
            "flags": flags, "openFlags": _open_flags(i, flags), "missing": missing}


def _camel(name):
    head, *rest = name.split("_")
    return head + "".join(p.title() for p in rest)


def _open_flags(i, flags=None):
    """Review flags still needing attention. A patient correction of the line resolves them (the patient read the document)."""
    flags = flags if flags is not None else (json.loads(i["flags"]) if i.get("flags") else [])
    return [] if i["corrected"] else [f for f in flags if f in BLOCKING_FLAGS]


def summary(conn, rx_id, patient_id):
    rx = _rx_row(conn, rx_id, patient_id)
    items = _items(conn, rx_id)
    changes = json.loads(rx["activation"]) if rx["activation"] else None
    return {**_public_rx(rx), "counts": {d: sum(1 for i in items if i["decision"] == d) for d in ("pending", "accepted", "rejected")},
            "recordedChanges": {k: changes.get(k, []) for k in ("added", "updated", "discontinued")} if changes else None,
            "recordedChangeNames": [(schedule.get(conn, patient_id, m) or {}).get("name", m)
                                    for k in ("added", "updated", "discontinued") for m in changes.get(k, [])] if changes else []}


def detail(conn, rx_id, patient_id):
    rx = _rx_row(conn, rx_id, patient_id)
    if not rx:
        raise RxError(404, "Prescription not found")
    items = _items(conn, rx_id)
    out = {**_public_rx(rx), "items": [_public_item(i) for i in items]}
    out["plan"] = plan(conn, rx, items, patient_id) if rx["status"] == "draft" else None
    out["activation"] = json.loads(rx["activation"]) if rx["activation"] else None
    out["pages"] = pages(conn, rx_id)
    out["events"] = events(conn, rx_id)
    return out


def _editable(conn, rx_id, patient_id):
    rx = _rx_row(conn, rx_id, patient_id)
    if not rx:
        raise RxError(404, "Prescription not found")
    if rx["status"] != "draft":
        raise RxError(409, f"Prescription is {rx['status']} and can no longer be changed")
    return rx


class _Clean(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def _blank(cls, v):
        if isinstance(v, str):
            v = v.strip()
            return v or None
        return v


class RxMeta(_Clean):
    prescribedDate: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    clinicianName: Optional[str] = Field(default=None, max_length=120)
    clinicianRegistration: Optional[str] = Field(default=None, max_length=60)


class _Details(_Clean):
    genericName: Optional[str] = Field(default=None, max_length=80)
    formulation: Optional[str] = Field(default=None, max_length=40)
    dose: Optional[str] = Field(default=None, max_length=40)
    route: Optional[str] = Field(default=None, max_length=40)
    frequency: Optional[str] = Field(default=None, max_length=60)
    timing: Optional[str] = Field(default=None, max_length=120)
    duration: Optional[str] = Field(default=None, max_length=40)


class ItemEdit(_Details):
    action: Optional[Literal["add", "update", "discontinue"]] = None
    targetMedicineId: Optional[str] = Field(default=None, max_length=64)
    name: Optional[str] = Field(default=None, max_length=120)
    strength: Optional[str] = Field(default=None, max_length=40)
    time: Optional[str] = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    instruction: Optional[str] = Field(default=None, max_length=200)
    decision: Optional[Literal["pending", "accepted", "rejected"]] = None


class ItemNew(_Details):
    action: Literal["add", "update", "discontinue"] = "add"
    targetMedicineId: Optional[str] = Field(default=None, max_length=64)
    name: Optional[str] = Field(default=None, max_length=120)
    strength: Optional[str] = Field(default=None, max_length=40)
    time: Optional[str] = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    instruction: Optional[str] = Field(default=None, max_length=200)


_COLUMN = {"action": "action", "targetMedicineId": "target_medicine_id", "name": "name", "strength": "strength", "time": "time",
           "instruction": "instruction", "decision": "decision", "genericName": "generic_name", "formulation": "formulation",
           "dose": "dose", "route": "route", "frequency": "frequency", "timing": "timing", "duration": "duration"}


def update_meta(conn, rx_id, patient_id, meta: RxMeta, now_iso):
    _editable(conn, rx_id, patient_id)
    conn.execute("UPDATE prescriptions SET prescribed_date=?, clinician_name=?, clinician_registration=?, updated_at=? WHERE id=?",
                 (meta.prescribedDate, meta.clinicianName, meta.clinicianRegistration, now_iso, rx_id))
    record_event(conn, rx_id, "details_edited", None, now_iso)


def add_item(conn, rx_id, patient_id, item: ItemNew, now_iso):
    """A line the patient typed in from their document (manual transcription; the only way an image gets lines)."""
    _editable(conn, rx_id, patient_id)
    pos = conn.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM prescription_items WHERE prescription_id=?", (rx_id,)).fetchone()[0]
    data = {"action": item.action, "target": item.targetMedicineId, "name": item.name, "strength": item.strength, "time": item.time,
            "instruction": item.instruction, "source": "Entered by the patient from their prescription document",
            **{f: getattr(item, _camel(f)) for f in DETAIL_FIELDS}}
    item_id = _insert_item(conn, rx_id, pos, data, origin="patient_entered", now_iso=now_iso)
    conn.execute("UPDATE prescriptions SET updated_at=? WHERE id=?", (now_iso, rx_id))
    record_event(conn, rx_id, "line_added", {"itemId": item_id, "name": item.name}, now_iso)
    return item_id


def edit_item(conn, rx_id, item_id, patient_id, edit: ItemEdit, now_iso):
    """Patient correction / decision. Editing a field drops its recorded translations (never shown stale)."""
    _editable(conn, rx_id, patient_id)
    item = next((i for i in _items(conn, rx_id) if i["id"] == item_id), None)
    if not item:
        raise RxError(404, "Item not found")
    changes = edit.model_dump(exclude_unset=True)
    updates, corrected = {}, False
    for key, column in _COLUMN.items():
        if key in changes and changes[key] != item[column]:
            updates[column] = changes[key]
            if key != "decision":
                corrected = True
            if key in ("name", "instruction"):
                updates[f"{column}_ta"] = None
                updates[f"{column}_hi"] = None
    if corrected and "decision" not in changes and item["decision"] == "accepted":
        updates["decision"] = "pending"  # a corrected line must be re-accepted
    if not updates:
        return
    sets = ", ".join(f"{c}=?" for c in updates)
    conn.execute(f"UPDATE prescription_items SET {sets}, corrected=corrected OR ?, updated_at=? WHERE id=?",
                 (*updates.values(), int(corrected), now_iso, item_id))
    conn.execute("UPDATE prescriptions SET updated_at=? WHERE id=?", (now_iso, rx_id))
    fields = sorted(k for k in changes if k != "decision" and _COLUMN[k] in updates)
    if fields:
        record_event(conn, rx_id, "line_corrected", {"itemId": item_id, "name": item["name"], "fields": fields}, now_iso)
    if "decision" in changes and "decision" in updates:
        record_event(conn, rx_id, "line_" + changes["decision"], {"itemId": item_id, "name": item["name"]}, now_iso)


def reject(conn, rx_id, patient_id, now_iso):
    _editable(conn, rx_id, patient_id)
    conn.execute("UPDATE prescriptions SET status='rejected', updated_at=? WHERE id=?", (now_iso, rx_id))
    record_event(conn, rx_id, "rejected", None, now_iso)


# --------------------------------------------------------------------------
# Plan (reconciliation) and activation
# --------------------------------------------------------------------------

COMPARED = ("name", "strength", "time", "instruction", "dose", "frequency")
CHANGE_KIND = {"time": "changed_timing", "strength": "changed_strength", "dose": "changed_dose", "instruction": "changed_instructions",
               "frequency": "changed_frequency", "name": "changed_name"}


def _norm(name):
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def _merged(before, item):
    """Values after an update: what the line states, else the recorded value. A detail that is not printed on the
    document is 'not stated', not a change — so it never erases what is recorded."""
    out = {}
    for f in schedule.FIELDS:
        if f in ("name_ta", "name_hi", "instruction_ta", "instruction_hi"):
            base = f.rsplit("_", 1)[0]
            out[f] = before.get(f) if item.get(base) is None or _same(base, before.get(base), item.get(base)) else item.get(f)
        else:
            out[f] = item.get(f) if item.get(f) is not None else before.get(f)
    return out


def plan(conn, rx, items, patient_id):
    active = schedule.medicines(conn, patient_id)
    by_id = {m["id"]: m for m in active}
    by_name = {}
    for m in active:
        by_name.setdefault(_norm(m["name"]), m)
    adds, updates, discontinues, rejected, blockers, same = [], [], [], [], [], []
    classes = []
    targeted, new_names = {}, {}

    def block(item, code, message, kind="requires_clarification"):
        blockers.append({"itemId": item["id"], "code": code, "message": message})
        classes.append({"itemId": item["id"], "name": item["name"], "kinds": [kind]})

    for i in items:
        label = i["name"] or "(unnamed line)"
        if i["decision"] == "pending":
            block(i, "needs_decision", f"Accept or reject '{label}'", kind="awaiting_decision")
            continue
        if i["decision"] == "rejected":
            rejected.append({"itemId": i["id"], "name": i["name"], "action": i["action"]})
            continue
        open_flags = _open_flags(i)
        if open_flags:
            block(i, "needs_review", f"'{label}' needs review: {', '.join(open_flags)}. Correct it from the document, or reject it.")
            continue
        if i["action"] in ("update", "discontinue"):
            target = by_id.get(i["target_medicine_id"])
            if not target:
                block(i, "no_target", f"'{label}' must point to a medicine in your active schedule")
                continue
            if i["target_medicine_id"] in targeted:
                block(i, "conflict", f"More than one line changes {target['name']}", kind="conflicting_information")
                continue
            targeted[i["target_medicine_id"]] = i["id"]
        values = {f: i.get(f) for f in schedule.FIELDS}
        if i["action"] == "update":
            values = _merged(by_id[i["target_medicine_id"]], i)
        if i["action"] != "discontinue":
            missing = [f for f in REQUIRED if not values.get(f)]
            if missing:
                block(i, "missing", f"'{label}' is missing: {', '.join(missing)} (Aara never fills these in)")
                continue
        if i["action"] == "add":
            existing = by_name.get(_norm(i["name"]))
            if existing:
                block(i, "duplicate", f"{existing['name']} is already active; change this line to an update or reject it",
                      kind="conflicting_information")
                continue
            if _norm(i["name"]) in new_names:
                block(i, "duplicate", f"'{label}' is added twice on this prescription", kind="conflicting_information")
                continue
            new_names[_norm(i["name"])] = i["id"]
            adds.append({"itemId": i["id"], "after": _public_values(values)})
            classes.append({"itemId": i["id"], "name": i["name"], "kinds": ["new"]})
        elif i["action"] == "update":
            before = by_id[i["target_medicine_id"]]
            # A detail recorded for the first time (e.g. dose, when the schedule never recorded one) is not a "change".
            changed = [f for f in COMPARED if before.get(f) is not None and not _same(f, before.get(f), values.get(f))]
            recorded = [f for f in COMPARED if before.get(f) is None and values.get(f) is not None]
            if not changed:
                # Same as the recorded schedule: listed as unchanged and not applied (no history entry).
                same.append({"itemId": i["id"], "medicineId": before["id"], "values": _public_values(before)})
                classes.append({"itemId": i["id"], "name": i["name"], "kinds": ["unchanged"]})
                continue
            updates.append({"itemId": i["id"], "medicineId": before["id"], "before": _public_values(before), "after": _public_values(values),
                            "changed": changed, "newlyRecorded": recorded})
            classes.append({"itemId": i["id"], "name": i["name"], "kinds": [CHANGE_KIND[f] for f in changed]})
        else:
            before = by_id[i["target_medicine_id"]]
            discontinues.append({"itemId": i["id"], "medicineId": before["id"], "before": _public_values(before)})
            classes.append({"itemId": i["id"], "name": i["name"], "kinds": ["discontinuation"]})
    if not (adds or updates or discontinues) and not blockers:
        blockers.append({"itemId": None, "code": "nothing_to_activate", "message": "No accepted changes. Reject the prescription instead."})
    changed_ids = {u["medicineId"] for u in updates} | {d["medicineId"] for d in discontinues}
    unchanged = [_public_values(m) | {"id": m["id"]} for m in active if m["id"] not in changed_ids]
    body = {"additions": adds, "updates": updates, "discontinuations": discontinues, "rejected": rejected, "unchanged": unchanged,
            "confirmedUnchanged": same, "classifications": classes, "blockers": blockers}
    fingerprint = json.dumps({"rx": rx["id"], "updated": rx["updated_at"], "items": [(i["id"], i["updated_at"], i["decision"]) for i in items],
                              "active": [(m["id"], m["updated_at"], m["status"]) for m in active], "plan": body}, sort_keys=True, ensure_ascii=False)
    body["planToken"] = hashlib.sha256(fingerprint.encode()).hexdigest()[:20]
    body["canActivate"] = not blockers
    return body


def _same(field, a, b):
    if field == "name":
        return _norm(a) == _norm(b)
    if field in ("instruction", "dose", "frequency"):
        return _norm(a) == _norm(b)
    return (a or None) == (b or None)


def _public_values(m):
    return {f: m.get(f) for f in ("name", "strength", "time", "instruction", "dose", "frequency", "duration")}


def activate(conn, rx_id, patient_id, plan_token, now_iso):
    """Apply an explicitly confirmed plan. Caller must hold a write transaction (BEGIN IMMEDIATE)."""
    rx = _rx_row(conn, rx_id, patient_id)
    if not rx:
        raise RxError(404, "Prescription not found")
    if rx["status"] == "activated":  # repeated submission: same result, nothing applied twice
        return {**json.loads(rx["activation"]), "alreadyActivated": True}
    if rx["status"] != "draft":
        raise RxError(409, f"Prescription is {rx['status']}")
    items = _items(conn, rx_id)
    current = plan(conn, rx, items, patient_id)
    if current["blockers"]:
        raise RxError(409, "Resolve the review items first: " + "; ".join(b["message"] for b in current["blockers"]))
    if plan_token != current["planToken"]:
        raise RxError(409, "The prescription or schedule changed since you reviewed it. Please review the changes again.")
    by_item = {i["id"]: i for i in items}
    added, updated, discontinued = [], [], []
    for a in current["additions"]:
        item = by_item[a["itemId"]]
        med_id = f"rx-{re.sub(r'[^a-z0-9]+', '-', _norm(item['name'])).strip('-')[:24]}-{uuid.uuid4().hex[:6]}"
        schedule.add(conn, patient_id, med_id, {f: item.get(f) for f in schedule.FIELDS}, rx_id, now_iso)
        added.append(med_id)
    for u in current["updates"]:
        item = by_item[u["itemId"]]
        before = schedule.get(conn, patient_id, u["medicineId"])
        schedule.update(conn, patient_id, u["medicineId"], _merged(before, item), rx_id, now_iso)
        updated.append(u["medicineId"])
    for d in current["discontinuations"]:
        schedule.discontinue(conn, patient_id, d["medicineId"], rx_id, now_iso)
        discontinued.append(d["medicineId"])
    result = {"prescriptionId": rx_id, "activatedAt": now_iso, "added": added, "updated": updated, "discontinued": discontinued,
              "unchanged": [m["id"] for m in current["unchanged"]], "verification": schedule.PATIENT_CONFIRMED,
              "clinicianConfirmationAcknowledged": True, "synthetic": rx["kind"] in ("demo", "sample"),
              "classifications": current["classifications"]}
    conn.execute("UPDATE prescriptions SET status='activated', verification=?, activated_at=?, activation=?, updated_at=? WHERE id=? AND status='draft'",
                 (schedule.PATIENT_CONFIRMED, now_iso, json.dumps(result), now_iso, rx_id))
    record_event(conn, rx_id, "activated", {"added": added, "updated": updated, "discontinued": discontinued}, now_iso)
    return {**result, "alreadyActivated": False}


def stored_files(conn, patient_id):
    return [r[0] for r in conn.execute("SELECT stored_name FROM prescriptions WHERE patient_id=? AND stored_name IS NOT NULL", (patient_id,))]


def delete_all(conn, patient_id):
    ids = [r[0] for r in conn.execute("SELECT id FROM prescriptions WHERE patient_id=?", (patient_id,))]
    for table in ("prescription_items", "prescription_pages", "prescription_events"):
        conn.executemany(f"DELETE FROM {table} WHERE prescription_id=?", [(i,) for i in ids])
    conn.execute("DELETE FROM prescriptions WHERE patient_id=?", (patient_id,))
