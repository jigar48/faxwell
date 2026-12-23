import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import Cookie, Depends, FastAPI, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict
from pydantic import Field as PField
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from . import service
from .config import get_settings
from .db import get_db
from .doctypes import SPECS, TYPE_LABELS
from .models import AuditEvent, Document, ExtractionRun, Field, Job, User
from .security import COOKIE, admin, audit, current_user, integration, login, logout, reviewer
from .validation import validate

settings = get_settings()
_docs = settings.environment == "development"
app = FastAPI(title="Faxwell", docs_url="/api/docs" if _docs else None, redoc_url=None,
              openapi_url="/api/openapi.json" if _docs else None)
Db = Annotated[Session, Depends(get_db)]
AnyUser = Annotated[User, Depends(current_user)]
Reviewer = Annotated[User, Depends(reviewer)]
Admin = Annotated[User, Depends(admin)]


@app.middleware("http")
async def no_store(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("cache-control", "no-store")
    response.headers["x-content-type-options"] = "nosniff"
    return response


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginIn(Body):
    email: str = PField(max_length=254)
    password: str = PField(max_length=200)


class EditIn(Body):
    version: int
    doc_type: str | None = None
    values: dict[str, Annotated[str, PField(max_length=2000)] | None] = {}
    verify: list[str] = []
    single_item: bool = False


class ApproveIn(Body):
    version: int
    acknowledged: list[str] = []


class RejectIn(Body):
    version: int
    reason: str = PField(min_length=3, max_length=500)


def user_out(user: User):
    return {"email": user.email, "name": user.name, "role": user.role,
            "demo": settings.demo_mode, "extractor": settings.extractor}


def summary(doc: Document):
    values = {f.name: f.value for f in doc.fields}
    # Leaves out the duplicate check, which needs a query per document.
    issues = [i for i in validate(doc.doc_type, values, today=service.now().date(), multiple_items=doc.multiple_items)
              if i.severity == "error"] if doc.status == "needs_review" else []
    return {"id": doc.id, "filename": doc.filename, "source": doc.source, "status": doc.status,
            "doc_type": doc.doc_type, "type_label": TYPE_LABELS.get(doc.doc_type or ""),
            "received_at": doc.received_at, "decided_at": doc.decided_at, "decided_by": doc.decided_by,
            "patient_name": values.get("patient_name"), "drug_name": values.get("drug_name"),
            "to_check": sum(1 for f in doc.fields if f.value and f.confidence != "high" and not f.verified),
            "missing": sum(i.code == "missing" for i in issues), "errors": sum(i.code != "missing" for i in issues),
            "check_type": doc.status == "needs_review" and (doc.doc_type not in SPECS or doc.type_confidence != "high")}


def detail(db: Session, doc: Document):
    issues = service.issues_for(db, doc) if doc.status == "needs_review" else []
    check = service.needs_check(doc, issues) if doc.status == "needs_review" else set()
    specs = {s.name: s for s in SPECS.get(doc.doc_type or "", [])}
    return {**summary(doc), "version": doc.version, "type_confidence": doc.type_confidence,
            "multiple_items": doc.multiple_items, "pages": doc.pages, "error": doc.error,
            "reject_reason": doc.reject_reason, "types": TYPE_LABELS, "approvable": doc.doc_type in SPECS,
            "issues": [i.as_dict() for i in issues],
            "fields": [{"name": f.name, "label": specs[f.name].label, "required": specs[f.name].required,
                        "value": f.value, "extracted_value": f.extracted_value, "confidence": f.confidence,
                        "page": f.page, "box": f.box, "verified": f.verified, "needs_check": f.name in check}
                       for f in sorted(doc.fields, key=lambda f: list(specs).index(f.name))]}


def read_upload(file: UploadFile) -> bytes:
    limit = settings.max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"Files can be up to {settings.max_upload_mb} MB.")
    return data


# --- health and sign-in ---

@app.get("/api/health")
def health(db: Db):
    db.execute(text("SELECT 1"))
    return {"ok": True}


@app.post("/api/login")
def sign_in(body: LoginIn, response: Response, db: Db):
    user, token = login(db, body.email, body.password)
    response.set_cookie(COOKIE, token, max_age=settings.session_hours * 3600, httponly=True,
                        secure=settings.cookie_secure, samesite="lax", path="/")
    return user_out(user)


@app.post("/api/logout")
def sign_out(response: Response, user: AnyUser, db: Db, token: Annotated[str | None, Cookie(alias=COOKIE)] = None):
    logout(db, token)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@app.get("/api/me")
def me(user: AnyUser):
    return user_out(user)


# --- documents ---

@app.get("/api/documents")
def list_documents(user: AnyUser, db: Db, status: str = "open", limit: Annotated[int, Query(ge=1, le=200)] = 100):
    groups = {"open": ["queued", "processing", "needs_review", "failed"], "approved": ["approved"], "rejected": ["rejected"]}
    if status not in groups:
        raise HTTPException(422, "Unknown status.")
    # Oldest first in the queue, so nothing waits forever; newest first in the archives.
    order = Document.received_at.asc() if status == "open" else Document.decided_at.desc()
    docs = db.scalars(select(Document).where(Document.status.in_(groups[status])).options(
        selectinload(Document.fields)).order_by(order).limit(limit))
    counts = dict(db.execute(select(Document.status, func.count()).group_by(Document.status)).all())
    return {"documents": [summary(d) for d in docs],
            "counts": {k: sum(counts.get(s, 0) for s in v) for k, v in groups.items()}}


@app.post("/api/documents", status_code=201)
def upload(file: UploadFile, user: Reviewer, db: Db):
    data = read_upload(file)
    return {"id": service.create_document(db, filename=file.filename or "document", data=data,
                                          source="upload", actor=user.email).id}


@app.get("/api/documents/{document_id}")
def read_document(document_id: uuid.UUID, user: AnyUser, db: Db):
    doc = service.get_document(db, document_id)
    if doc.status == "needs_review" and not doc.review_started_at and user.role != "viewer":
        doc.review_started_at = service.now()
    # The page polls while a document is processing; log one view per person per 10 minutes.
    recent = db.scalar(select(AuditEvent.id).where(
        AuditEvent.document_id == doc.id, AuditEvent.actor == user.email, AuditEvent.action == "document.viewed",
        AuditEvent.at > service.now() - timedelta(minutes=10)).limit(1))
    if not recent:
        audit(db, user.email, "document.viewed", doc.id)
    db.commit()
    return detail(db, doc)


@app.get("/api/documents/{document_id}/pages/{number}")
def page_image(document_id: uuid.UUID, number: int, user: AnyUser, db: Db):
    doc = service.get_document(db, document_id)
    if not 1 <= number <= len(doc.pages):
        raise HTTPException(404, "Page not found.")
    return FileResponse(service.document_dir(doc.id) / f"page-{number}.png", media_type="image/png")


@app.patch("/api/documents/{document_id}")
def edit_document(document_id: uuid.UUID, body: EditIn, user: Reviewer, db: Db):
    return detail(db, service.edit(db, document_id, user.email, version=body.version, doc_type=body.doc_type,
                                   values=body.values, verify=body.verify, single_item=body.single_item))


@app.post("/api/documents/{document_id}/approve")
def approve_document(document_id: uuid.UUID, body: ApproveIn, user: Reviewer, db: Db):
    return detail(db, service.approve(db, document_id, user.email, version=body.version, acknowledged=body.acknowledged))


@app.post("/api/documents/{document_id}/reject")
def reject_document(document_id: uuid.UUID, body: RejectIn, user: Reviewer, db: Db):
    return detail(db, service.reject(db, document_id, user.email, version=body.version, reason=body.reason))


@app.post("/api/documents/{document_id}/retry")
def retry_document(document_id: uuid.UUID, user: Reviewer, db: Db):
    return detail(db, service.retry(db, document_id, user.email))


@app.post("/api/documents/{document_id}/manual")
def manual_document(document_id: uuid.UUID, user: Reviewer, db: Db):
    return detail(db, service.take_over(db, document_id, user.email))


@app.get("/api/documents/{document_id}/history")
def document_history(document_id: uuid.UUID, user: AnyUser, db: Db):
    return [event_out(e) for e in service.history(db, document_id)]


# --- insights and audit ---

@app.get("/api/insights")
def insights(user: AnyUser, db: Db, days: Annotated[int, Query(ge=1, le=365)] = 30):
    since = service.now() - timedelta(days=days)
    done = select(Document).where(Document.status == "approved", Document.decided_at >= since).subquery()
    review_seconds = func.extract("epoch", done.c.decided_at - done.c.review_started_at)
    approved, median = db.execute(select(func.count(), func.percentile_cont(0.5).within_group(review_seconds))
                                  .select_from(done)).one()
    # A field was right if the approved value equals what the extractor read.
    changed = Field.value.is_distinct_from(Field.extracted_value)
    filled = Field.value.is_not(None) | Field.extracted_value.is_not(None)
    rows = db.execute(select(Field.name, func.count(), func.count().filter(~changed)).join(
        done, done.c.id == Field.document_id).where(filled).group_by(Field.name)).all()
    labels = {s.name: s.label for specs in SPECS.values() for s in specs}
    runs, cost, latency = db.execute(select(
        func.count(), func.coalesce(func.sum(ExtractionRun.cost_usd), 0),
        func.percentile_cont(0.5).within_group(ExtractionRun.latency_ms)).where(ExtractionRun.created_at >= since)).one()
    total, right = sum(r[1] for r in rows), sum(r[2] for r in rows)
    return {"days": days, "approved": approved, "median_review_seconds": median,
            "field_accuracy": right / total if total else None, "runs": runs, "cost_usd": cost,
            "median_latency_ms": latency,
            "failed_deliveries": db.scalar(select(func.count()).select_from(Job).where(
                Job.kind == "webhook", Job.status == "dead")),
            "fields": sorted(({"label": labels.get(n, n), "total": t, "right": r, "accuracy": r / t} for n, t, r in rows),
                             key=lambda f: (f["accuracy"], f["label"]))}


def event_out(e: AuditEvent):
    return {"id": e.id, "at": e.at, "actor": e.actor, "action": e.action, "document_id": e.document_id, "detail": e.detail}


@app.get("/api/audit")
def audit_log(user: Admin, db: Db, before: int | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 100):
    query = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
    if before:
        query = query.where(AuditEvent.id < before)
    return [event_out(e) for e in db.scalars(query)]


# --- API for other systems (bearer key) ---

@app.post("/api/v1/documents", status_code=201)
def ingest(file: UploadFile, db: Db, actor: Annotated[str, Depends(integration)]):
    data = read_upload(file)
    return {"id": service.create_document(db, filename=file.filename or "document", data=data, source="api", actor=actor).id}


@app.get("/api/v1/records")
def records(db: Db, actor: Annotated[str, Depends(integration)], after: int = 0,
            limit: Annotated[int, Query(ge=1, le=200)] = 100):
    docs = db.scalars(select(Document).where(Document.record_seq > after).options(selectinload(Document.fields))
                      .order_by(Document.record_seq).limit(limit)).all()
    audit(db, actor, "records.read", after=after, count=len(docs))
    db.commit()
    return {"records": [service.record(d) for d in docs], "next_after": docs[-1].record_seq if docs else after}
