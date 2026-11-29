"""Prescription records, review and schedule activation (synthetic demo).

Flow: prescription (demo or uploaded file) -> candidate lines reviewed by the patient ->
plan (additions / updates / discontinuations / unchanged / blockers) -> explicit activation.

Safety rules enforced here:
- Uploaded files are stored as documents only. No OCR or AI extraction is performed, so an
  upload has no candidate lines until the patient types them in.
- Missing name, strength or time is never filled in; it blocks activation.
- Patient confirmation is recorded as 'patient_confirmed', never as clinician verification.
- Activation needs explicit confirmation plus the current plan token, runs in one locked
  transaction, and is idempotent (a repeated submission returns the stored result).
- An active medicine that a prescription does not mention is never discontinued.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import uuid
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

import schedule

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_TYPES = {  # extension -> (content types accepted, magic-byte prefixes)
    "pdf": ({"application/pdf"}, (b"%PDF-",)),
    "png": ({"image/png"}, (b"\x89PNG\r\n\x1a\n",)),
    "jpg": ({"image/jpeg", "image/jpg"}, (b"\xff\xd8\xff",)),
    "jpeg": ({"image/jpeg", "image/jpg"}, (b"\xff\xd8\xff",)),
}
STORED_TYPE = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg"}
REQUIRED = ("name", "strength", "time")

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


def create_tables(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS prescriptions (id TEXT PRIMARY KEY, patient_id TEXT NOT NULL, title TEXT NOT NULL, "
                 "kind TEXT NOT NULL, prescribed_date TEXT, clinician_name TEXT, clinician_registration TEXT, status TEXT NOT NULL, "
                 "verification TEXT NOT NULL, file_name TEXT, stored_name TEXT, content_type TEXT, size_bytes INTEGER, sha256 TEXT, "
                 "created_at TEXT NOT NULL, updated_at TEXT NOT NULL, activated_at TEXT, activation TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS prescription_items (id TEXT PRIMARY KEY, prescription_id TEXT NOT NULL, position INTEGER NOT NULL, "
                 "action TEXT NOT NULL, target_medicine_id TEXT, name TEXT, name_ta TEXT, name_hi TEXT, strength TEXT, time TEXT, "
                 "instruction TEXT, instruction_ta TEXT, instruction_hi TEXT, source_text TEXT NOT NULL, origin TEXT NOT NULL, "
                 "decision TEXT NOT NULL DEFAULT 'pending', corrected INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL)")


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
        raise RxError(413, "The file is larger than 5 MB")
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
           file_meta=None, items=()):
    rx_id = f"rx-{uuid.uuid4().hex[:12]}"
    fm = file_meta or {}
    conn.execute("INSERT INTO prescriptions (id, patient_id, title, kind, prescribed_date, clinician_name, clinician_registration, status, "
                 "verification, file_name, stored_name, content_type, size_bytes, sha256, created_at, updated_at) "
                 "VALUES (?,?,?,?,?,?,?, 'draft', 'unverified', ?,?,?,?,?,?,?)",
                 (rx_id, patient_id, title, kind, prescribed_date, clinician_name, clinician_registration, fm.get("file_name"),
                  fm.get("stored_name"), fm.get("content_type"), fm.get("size_bytes"), fm.get("sha256"), now_iso, now_iso))
    for pos, item in enumerate(items):
        _insert_item(conn, rx_id, pos, item, origin="demo_candidate", now_iso=now_iso)
    return rx_id


def _insert_item(conn, rx_id, pos, item, origin, now_iso):
    item_id = f"item-{uuid.uuid4().hex[:10]}"
    conn.execute("INSERT INTO prescription_items (id, prescription_id, position, action, target_medicine_id, name, name_ta, name_hi, strength, "
                 "time, instruction, instruction_ta, instruction_hi, source_text, origin, decision, corrected, updated_at) "
                 "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'pending', 0, ?)",
                 (item_id, rx_id, pos, item["action"], item.get("target"), item.get("name"), item.get("name_ta"), item.get("name_hi"),
                  item.get("strength"), item.get("time"), item.get("instruction"), item.get("instruction_ta"), item.get("instruction_hi"),
                  item["source"], origin, now_iso))
    return item_id


def create_demo(conn, patient_id, now_iso):
    """The predefined synthetic demo prescription. Reuses an open (draft) demo instead of duplicating it."""
    row = conn.execute("SELECT id FROM prescriptions WHERE patient_id=? AND kind='demo' AND status='draft' ORDER BY created_at DESC LIMIT 1",
                       (patient_id,)).fetchone()
    if row:
        return row[0], False
    d = DEMO_PRESCRIPTION
    return create(conn, patient_id, now_iso, title=d["title"], kind="demo", prescribed_date=d["prescribedDate"],
                  clinician_name=d["clinicianName"], clinician_registration=d["clinicianRegistration"], items=d["items"]), True


def list_all(conn, patient_id):
    cur = conn.execute("SELECT id FROM prescriptions WHERE patient_id=? ORDER BY created_at DESC, id", (patient_id,))
    return [summary(conn, r[0], patient_id) for r in cur.fetchall()]


def _public_rx(rx):
    return {"id": rx["id"], "title": rx["title"], "kind": rx["kind"], "synthetic": rx["kind"] == "demo",
            "prescribedDate": rx["prescribed_date"], "clinicianName": rx["clinician_name"], "clinicianRegistration": rx["clinician_registration"],
            "status": rx["status"], "verification": rx["verification"],
            "file": {"name": rx["file_name"], "contentType": rx["content_type"], "sizeBytes": rx["size_bytes"]} if rx["stored_name"] else None,
            "createdAt": rx["created_at"], "updatedAt": rx["updated_at"], "activatedAt": rx["activated_at"]}


def _public_item(i):
    missing = [f for f in REQUIRED if not i[f]] if i["action"] != "discontinue" else []
    return {"id": i["id"], "action": i["action"], "targetMedicineId": i["target_medicine_id"],
            **{k: i[k] for k in ("name", "name_ta", "name_hi", "strength", "time", "instruction", "instruction_ta", "instruction_hi")},
            "source": i["source_text"], "origin": i["origin"], "decision": i["decision"], "corrected": bool(i["corrected"]),
            "missing": missing}


def summary(conn, rx_id, patient_id):
    rx = _rx_row(conn, rx_id, patient_id)
    items = _items(conn, rx_id)
    return {**_public_rx(rx), "counts": {d: sum(1 for i in items if i["decision"] == d) for d in ("pending", "accepted", "rejected")}}


def detail(conn, rx_id, patient_id):
    rx = _rx_row(conn, rx_id, patient_id)
    if not rx:
        raise RxError(404, "Prescription not found")
    items = _items(conn, rx_id)
    out = {**_public_rx(rx), "items": [_public_item(i) for i in items]}
    out["plan"] = plan(conn, rx, items, patient_id) if rx["status"] == "draft" else None
    out["activation"] = json.loads(rx["activation"]) if rx["activation"] else None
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


class ItemEdit(_Clean):
    action: Optional[Literal["add", "update", "discontinue"]] = None
    targetMedicineId: Optional[str] = Field(default=None, max_length=64)
    name: Optional[str] = Field(default=None, max_length=120)
    strength: Optional[str] = Field(default=None, max_length=40)
    time: Optional[str] = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    instruction: Optional[str] = Field(default=None, max_length=200)
    decision: Optional[Literal["pending", "accepted", "rejected"]] = None


class ItemNew(_Clean):
    action: Literal["add", "update", "discontinue"] = "add"
    targetMedicineId: Optional[str] = Field(default=None, max_length=64)
    name: Optional[str] = Field(default=None, max_length=120)
    strength: Optional[str] = Field(default=None, max_length=40)
    time: Optional[str] = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    instruction: Optional[str] = Field(default=None, max_length=200)


def update_meta(conn, rx_id, patient_id, meta: RxMeta, now_iso):
    _editable(conn, rx_id, patient_id)
    conn.execute("UPDATE prescriptions SET prescribed_date=?, clinician_name=?, clinician_registration=?, updated_at=? WHERE id=?",
                 (meta.prescribedDate, meta.clinicianName, meta.clinicianRegistration, now_iso, rx_id))


def add_item(conn, rx_id, patient_id, item: ItemNew, now_iso):
    """A line the patient typed in from their document (the only way an uploaded file gets candidates)."""
    _editable(conn, rx_id, patient_id)
    pos = conn.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM prescription_items WHERE prescription_id=?", (rx_id,)).fetchone()[0]
    data = {"action": item.action, "target": item.targetMedicineId, "name": item.name, "strength": item.strength, "time": item.time,
            "instruction": item.instruction, "source": "Entered by the patient from their prescription document"}
    item_id = _insert_item(conn, rx_id, pos, data, origin="patient_entered", now_iso=now_iso)
    conn.execute("UPDATE prescriptions SET updated_at=? WHERE id=?", (now_iso, rx_id))
    return item_id


def edit_item(conn, rx_id, item_id, patient_id, edit: ItemEdit, now_iso):
    """Patient correction / decision. Editing a field drops its recorded translations (never shown stale)."""
    _editable(conn, rx_id, patient_id)
    item = next((i for i in _items(conn, rx_id) if i["id"] == item_id), None)
    if not item:
        raise RxError(404, "Item not found")
    changes = edit.model_dump(exclude_unset=True)
    updates, corrected = {}, False
    mapping = {"action": "action", "targetMedicineId": "target_medicine_id", "name": "name", "strength": "strength", "time": "time",
               "instruction": "instruction", "decision": "decision"}
    for key, column in mapping.items():
        if key in changes and changes[key] != item[column]:
            updates[column] = changes[key]
            if key not in ("decision",):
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


def reject(conn, rx_id, patient_id, now_iso):
    _editable(conn, rx_id, patient_id)
    conn.execute("UPDATE prescriptions SET status='rejected', updated_at=? WHERE id=?", (now_iso, rx_id))


# --------------------------------------------------------------------------
# Plan and activation
# --------------------------------------------------------------------------

def _norm(name):
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def plan(conn, rx, items, patient_id):
    active = schedule.medicines(conn, patient_id)
    by_id = {m["id"]: m for m in active}
    by_name = {}
    for m in active:
        by_name.setdefault(_norm(m["name"]), m)
    adds, updates, discontinues, rejected, blockers = [], [], [], [], []
    targeted, new_names = {}, {}

    def block(item, code, message):
        blockers.append({"itemId": item["id"], "code": code, "message": message})

    for i in items:
        label = i["name"] or "(unnamed line)"
        if i["decision"] == "pending":
            block(i, "needs_decision", f"Accept or reject '{label}'")
            continue
        if i["decision"] == "rejected":
            rejected.append({"itemId": i["id"], "name": i["name"], "action": i["action"]})
            continue
        values = {f: i[f] for f in schedule.FIELDS}
        if i["action"] in ("update", "discontinue"):
            target = by_id.get(i["target_medicine_id"])
            if not target:
                block(i, "no_target", f"'{label}' must point to a medicine in your active schedule")
                continue
            if i["target_medicine_id"] in targeted:
                block(i, "conflict", f"More than one line changes {target['name']}")
                continue
            targeted[i["target_medicine_id"]] = i["id"]
        if i["action"] != "discontinue":
            missing = [f for f in REQUIRED if not i[f]]
            if missing:
                block(i, "missing", f"'{label}' is missing: {', '.join(missing)} (Aara never fills these in)")
                continue
        if i["action"] == "add":
            existing = by_name.get(_norm(i["name"]))
            if existing:
                block(i, "duplicate", f"{existing['name']} is already active; change this line to an update or reject it")
                continue
            if _norm(i["name"]) in new_names:
                block(i, "duplicate", f"'{label}' is added twice on this prescription")
                continue
            new_names[_norm(i["name"])] = i["id"]
            adds.append({"itemId": i["id"], "after": _public_values(values)})
        elif i["action"] == "update":
            before = by_id[i["target_medicine_id"]]
            changed = [f for f in ("name", "strength", "time", "instruction") if not _same(f, before.get(f), values.get(f))]
            if not changed:
                block(i, "no_change", f"'{label}' matches the active schedule; reject it instead")
                continue
            updates.append({"itemId": i["id"], "medicineId": before["id"], "before": _public_values(before), "after": _public_values(values),
                            "changed": changed})
        else:
            before = by_id[i["target_medicine_id"]]
            discontinues.append({"itemId": i["id"], "medicineId": before["id"], "before": _public_values(before)})
    if not (adds or updates or discontinues) and not blockers:
        blockers.append({"itemId": None, "code": "nothing_to_activate", "message": "No accepted changes. Reject the prescription instead."})
    unchanged = [_public_values(m) | {"id": m["id"]} for m in active if m["id"] not in targeted]
    body = {"additions": adds, "updates": updates, "discontinuations": discontinues, "rejected": rejected, "unchanged": unchanged,
            "blockers": blockers}
    fingerprint = json.dumps({"rx": rx["id"], "updated": rx["updated_at"], "items": [(i["id"], i["updated_at"], i["decision"]) for i in items],
                              "active": [(m["id"], m["updated_at"], m["status"]) for m in active], "plan": body}, sort_keys=True, ensure_ascii=False)
    body["planToken"] = hashlib.sha256(fingerprint.encode()).hexdigest()[:20]
    body["canActivate"] = not blockers
    return body


def _same(field, a, b):
    if field == "name":
        return _norm(a) == _norm(b)
    return (a or None) == (b or None)


def _public_values(m):
    return {f: m.get(f) for f in ("name", "strength", "time", "instruction")}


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
        schedule.add(conn, patient_id, med_id, {f: item[f] for f in schedule.FIELDS}, rx_id, now_iso)
        added.append(med_id)
    for u in current["updates"]:
        item = by_item[u["itemId"]]
        schedule.update(conn, patient_id, u["medicineId"], {f: item[f] for f in schedule.FIELDS}, rx_id, now_iso)
        updated.append(u["medicineId"])
    for d in current["discontinuations"]:
        schedule.discontinue(conn, patient_id, d["medicineId"], rx_id, now_iso)
        discontinued.append(d["medicineId"])
    result = {"prescriptionId": rx_id, "activatedAt": now_iso, "added": added, "updated": updated, "discontinued": discontinued,
              "unchanged": [m["id"] for m in current["unchanged"]], "verification": schedule.PATIENT_CONFIRMED,
              "clinicianConfirmationAcknowledged": True, "synthetic": rx["kind"] == "demo"}
    conn.execute("UPDATE prescriptions SET status='activated', verification=?, activated_at=?, activation=?, updated_at=? WHERE id=? AND status='draft'",
                 (schedule.PATIENT_CONFIRMED, now_iso, json.dumps(result), now_iso, rx_id))
    return {**result, "alreadyActivated": False}


def stored_files(conn, patient_id):
    return [r[0] for r in conn.execute("SELECT stored_name FROM prescriptions WHERE patient_id=? AND stored_name IS NOT NULL", (patient_id,))]


def delete_all(conn, patient_id):
    ids = [r[0] for r in conn.execute("SELECT id FROM prescriptions WHERE patient_id=?", (patient_id,))]
    conn.executemany("DELETE FROM prescription_items WHERE prescription_id=?", [(i,) for i in ids])
    conn.execute("DELETE FROM prescriptions WHERE patient_id=?", (patient_id,))
