"""Document lifecycle: intake, edits, approval. Every state change happens here."""
import hashlib
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path, PurePath

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from .config import get_settings
from .doctypes import SPECS, TYPE_LABELS
from .models import AuditEvent, Document, Field, Job
from .rendering import sniff
from .security import audit
from .validation import Issue, normalize, validate

RECORD_FEED_LOCK = 7_302_001


def now() -> datetime:
    return datetime.now(UTC)


def document_dir(document_id: uuid.UUID) -> Path:
    return get_settings().storage_dir / str(document_id)


def create_document(db: Session, *, filename: str, data: bytes, source: str, actor: str) -> Document:
    content_type = sniff(data)
    if not content_type:
        raise HTTPException(415, "Upload a PDF, TIFF, PNG or JPEG.")
    doc = Document(id=uuid.uuid4(), filename=PurePath(filename.replace("\\", "/")).name[:255] or "document",
                   sha256=hashlib.sha256(data).hexdigest(), content_type=content_type, source=source)
    folder = document_dir(doc.id)
    folder.mkdir(parents=True)
    try:
        (folder / "original").write_bytes(data)
        db.add(doc)
        db.flush()
        db.add(Job(kind="extract", document_id=doc.id))
        audit(db, actor, "document.received", doc.id, filename=doc.filename, source=source)
        db.commit()
    except Exception:
        db.rollback()
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return doc


def get_document(db: Session, document_id: uuid.UUID, *, lock: bool = False) -> Document:
    query = select(Document).where(Document.id == document_id).options(selectinload(Document.fields))
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    doc = db.scalar(query)
    if not doc:
        raise HTTPException(404, "Document not found.")
    return doc


def find_duplicates(db: Session, doc: Document) -> list[dict]:
    values = {f.name: f.value for f in doc.fields}
    others = select(Document).where(Document.id != doc.id, Document.status != "rejected")
    found = {d.id: True for d in db.scalars(others.where(Document.sha256 == doc.sha256).limit(5))}
    date_field = "date_written" if doc.doc_type == "new_prescription" else "date_requested"
    keys = ["patient_name", "patient_dob", "drug_name", "strength", date_field]
    if doc.doc_type in SPECS and all(values.get(k) for k in keys):
        query = others.where(Document.doc_type == doc.doc_type)
        for key in keys:
            query = query.where(select(Field.id).where(
                Field.document_id == Document.id, Field.name == key,
                func.lower(func.left(Field.value, 200)) == values[key][:200].lower()).exists())
        for d in db.scalars(query.limit(5)):
            found.setdefault(d.id, False)
    names = dict(db.execute(select(Document.id, Document.filename).where(Document.id.in_(list(found)))).all()) if found else {}
    return [{"id": str(i), "filename": names[i], "same_file": same} for i, same in found.items()]


def issues_for(db: Session, doc: Document) -> list[Issue]:
    return validate(doc.doc_type, {f.name: f.value for f in doc.fields}, today=now().date(),
                    multiple_items=doc.multiple_items, duplicates=find_duplicates(db, doc))


def needs_check(doc: Document, issues: list[Issue]) -> set[str]:
    """Fields a person must look at individually before approving."""
    warned = {i.field for i in issues if i.severity == "warning" and i.field}
    return {f.name for f in doc.fields
            if not f.verified and ((f.value and f.confidence != "high") or f.name in warned)}


def reset_fields(doc: Document, doc_type: str):
    doc.doc_type = doc_type
    have = {f.name: f for f in doc.fields}
    wanted = [s.name for s in SPECS.get(doc_type, [])]
    doc.fields = [have.get(n) or Field(name=n, confidence="low", verified=False) for n in wanted]


def _open_for_change(db: Session, document_id: uuid.UUID, version: int) -> Document:
    doc = get_document(db, document_id, lock=True)
    if doc.status != "needs_review":
        raise HTTPException(409, "This document is not open for review.")
    if doc.version != version:
        raise HTTPException(409, "Someone else changed this document. Reload it to see the latest version.")
    doc.version += 1
    return doc


def edit(db: Session, document_id, actor: str, *, version: int, doc_type: str | None = None,
         values: dict[str, str | None] | None = None, verify: list[str] | None = None,
         single_item: bool = False) -> Document:
    doc = _open_for_change(db, document_id, version)
    if doc_type and doc_type != doc.doc_type:
        if doc_type not in TYPE_LABELS:
            raise HTTPException(422, "Unknown document type.")
        audit(db, actor, "document.retyped", doc.id, before=doc.doc_type, after=doc_type)
        reset_fields(doc, doc_type)
        doc.type_confidence = "high"
    if single_item and doc.multiple_items:
        doc.multiple_items = False
        audit(db, actor, "document.confirmed_single", doc.id)
    kinds = {s.name: s.kind for s in SPECS.get(doc.doc_type, [])}
    fields = {f.name: f for f in doc.fields}
    for name, raw in (values or {}).items():
        if name not in fields:
            raise HTTPException(422, f"Unknown field: {name}")
        value, item = normalize(kinds[name], raw), fields[name]
        if value != item.value:
            audit(db, actor, "field.changed", doc.id, field=name, before=item.value, after=value)
            item.value = value
        item.verified = True
    for name in verify or []:
        if name not in fields:
            raise HTTPException(422, f"Unknown field: {name}")
        if not fields[name].verified:
            fields[name].verified = True
            audit(db, actor, "field.confirmed", doc.id, field=name)
    db.commit()
    return doc


def approve(db: Session, document_id, actor: str, *, version: int, acknowledged: list[str]) -> Document:
    doc = _open_for_change(db, document_id, version)
    if doc.doc_type not in SPECS:
        raise HTTPException(422, "Only new prescriptions and refill requests can be approved.")
    issues = issues_for(db, doc)
    if any(i.severity == "error" for i in issues):
        raise HTTPException(422, "Fix the errors before approving.")
    if needs_check(doc, issues):
        raise HTTPException(422, "Confirm the highlighted fields before approving.")
    if {i.code for i in issues if i.severity == "warning" and not i.field} - set(acknowledged):
        raise HTTPException(422, "Confirm the warnings before approving.")
    # One approval at a time gets a number, so a client paging by cursor never misses a record.
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": RECORD_FEED_LOCK})
    doc.record_seq = (db.scalar(select(func.max(Document.record_seq))) or 0) + 1
    doc.status, doc.decided_at, doc.decided_by = "approved", now(), actor
    audit(db, actor, "document.approved", doc.id, acknowledged=acknowledged)
    if get_settings().webhook_url:
        db.add(Job(kind="webhook", document_id=doc.id))
    db.commit()
    return doc


def reject(db: Session, document_id, actor: str, *, version: int, reason: str) -> Document:
    doc = _open_for_change(db, document_id, version)
    doc.status, doc.decided_at, doc.decided_by, doc.reject_reason = "rejected", now(), actor, reason
    audit(db, actor, "document.rejected", doc.id, reason=reason)
    db.commit()
    return doc


def retry(db: Session, document_id, actor: str) -> Document:
    doc = get_document(db, document_id, lock=True)
    if doc.status != "failed":
        raise HTTPException(409, "Only failed documents can be retried.")
    doc.status, doc.error = "queued", None
    doc.version += 1
    db.add(Job(kind="extract", document_id=doc.id))
    audit(db, actor, "document.retried", doc.id)
    db.commit()
    return doc


def take_over(db: Session, document_id, actor: str) -> Document:
    """Let a person type in a document that the extractor could not read."""
    doc = get_document(db, document_id, lock=True)
    if doc.status != "failed" or not doc.pages:
        raise HTTPException(409, "This document has no readable pages to review.")
    reset_fields(doc, "other")
    doc.status, doc.error, doc.type_confidence, doc.processed_at = "needs_review", None, "low", now()
    doc.version += 1
    audit(db, actor, "document.manual_entry", doc.id)
    db.commit()
    return doc


def record(doc: Document) -> dict:
    """The approved record that other systems receive."""
    return {"schema": 1, "id": str(doc.id), "sequence": doc.record_seq, "type": doc.doc_type,
            "approved_at": doc.decided_at.isoformat(), "approved_by": doc.decided_by,
            "fields": {f.name: f.value for f in doc.fields}}


def history(db: Session, document_id) -> list[AuditEvent]:
    return list(db.scalars(select(AuditEvent).where(AuditEvent.document_id == document_id).order_by(AuditEvent.id)))
