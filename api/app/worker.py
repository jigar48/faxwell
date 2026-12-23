"""Background jobs on a Postgres queue. Run as many copies as you like: python -m app.worker"""
import hashlib
import hmac
import json
import logging
import os
import signal
import threading
import time
from datetime import timedelta

import httpx
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import session_factory
from .doctypes import SPECS
from .extraction import Extraction, ExtractionRefused, Extractor, build_extractor
from .models import Document, ExtractionRun, Job
from .rendering import UnreadableDocument, render
from .security import audit
from .service import document_dir, get_document, now, record, reset_fields
from .validation import normalize

log = logging.getLogger("faxwell.worker")
ACTOR = "system"


def claim(db: Session) -> Job | None:
    """Take one job. A running job whose lease expired belonged to a worker that died."""
    job = db.scalar(select(Job).where(or_(
        and_(Job.status == "ready", Job.run_after <= now()),
        and_(Job.status == "running", Job.locked_until < now()),
    )).order_by(Job.run_after, Job.id).limit(1).with_for_update(skip_locked=True))
    if job:
        job.status, job.attempts = "running", job.attempts + 1
        job.locked_until = now() + timedelta(seconds=get_settings().job_lease_seconds)
    db.commit()
    return job


def _still_ours(db: Session, job: Job) -> Job | None:
    """Lock the job, unless its lease ran out and another worker picked it up."""
    return db.scalar(select(Job).where(Job.id == job.id, Job.status == "running", Job.attempts == job.attempts)
                     .with_for_update().execution_options(populate_existing=True))


def run_extract(db: Session, job: Job, extractor: Extractor):
    settings = get_settings()
    doc = get_document(db, job.document_id, lock=True)
    if doc.status not in ("queued", "processing"):
        db.commit()
        return
    doc.status = "processing"
    db.commit()

    folder = document_dir(doc.id)
    sizes = render(folder / "original", doc.content_type, folder, settings.max_pages)
    doc.pages = sizes
    db.commit()
    paths = [folder / f"page-{i}.png" for i in range(1, len(sizes) + 1)]
    result = extractor.extract(folder / "original", doc.content_type, paths, sizes)

    if not _still_ours(db, job):
        db.rollback()
        return
    save_extraction(db, get_document(db, doc.id, lock=True), result, extractor.name)


def save_extraction(db: Session, doc: Document, result: Extraction, extractor_name: str):
    reset_fields(doc, result.doc_type)
    doc.type_confidence, doc.multiple_items = result.type_confidence, result.multiple_items
    kinds = {s.name: s.kind for s in SPECS.get(result.doc_type, [])}
    for item in doc.fields:
        if found := result.fields.get(item.name):
            item.value = item.extracted_value = normalize(kinds[item.name], found.value)
            item.confidence, item.page, item.box = found.confidence, found.page, found.box
    db.add(ExtractionRun(document_id=doc.id, extractor=extractor_name, model=result.model,
                         input_tokens=result.input_tokens, output_tokens=result.output_tokens,
                         cost_usd=result.cost_usd, latency_ms=result.latency_ms))
    doc.status, doc.error, doc.processed_at = "needs_review", None, now()
    doc.version += 1
    audit(db, ACTOR, "document.extracted", doc.id, extractor=extractor_name, model=result.model, type=result.doc_type)


def sign(secret: str, timestamp: str, body: bytes) -> str:
    return hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def run_webhook(db: Session, job: Job):
    settings = get_settings()
    doc = get_document(db, job.document_id)
    body = json.dumps(record(doc)).encode()
    db.commit()
    timestamp = str(int(time.time()))
    httpx.post(settings.webhook_url, content=body, timeout=20, headers={
        "content-type": "application/json", "x-faxwell-id": str(doc.id), "x-faxwell-timestamp": timestamp,
        "x-faxwell-signature": f"v1={sign(settings.webhook_secret, timestamp, body)}",
    }).raise_for_status()
    audit(db, ACTOR, "record.delivered", doc.id)


def process_one(extractor: Extractor) -> bool:
    with session_factory()() as db:
        job = claim(db)
        if not job:
            return False
        try:
            if job.kind == "extract":
                run_extract(db, job, extractor)
            else:
                run_webhook(db, job)
            if ours := _still_ours(db, job):
                ours.status, ours.last_error = "done", None
            db.commit()
        except Exception as e:  # any failure must release the job
            db.rollback()
            # The type only: exception messages can contain patient data.
            log.warning("job %s (%s) attempt %s failed: %s", job.id, job.kind, job.attempts, type(e).__name__)
            _fail(db, job, e)
        return True


def _fail(db: Session, job: Job, error: Exception):
    ours = _still_ours(db, job)
    if not ours:
        db.rollback()
        return
    permanent = isinstance(error, (UnreadableDocument, ExtractionRefused))
    ours.last_error = type(error).__name__
    if permanent or ours.attempts >= get_settings().job_max_attempts:
        ours.status = "dead"
        if ours.kind == "extract":
            doc = get_document(db, ours.document_id, lock=True)
            doc.status = "failed"
            doc.error = str(error) if permanent else "The document could not be read after several attempts."
            doc.version += 1
            audit(db, ACTOR, "document.failed", doc.id, reason=type(error).__name__)
        else:
            audit(db, ACTOR, "record.delivery_failed", ours.document_id, reason=type(error).__name__)
    else:
        ours.status = "ready"
        ours.run_after = now() + timedelta(seconds=min(10 * 2 ** ours.attempts, 900))
    db.commit()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    stop = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())
    extractor = build_extractor(get_settings())
    if extractor.name == "claude" and not os.environ.get("ANTHROPIC_API_KEY"):
        log.warning("ANTHROPIC_API_KEY is not set; documents will fail unless another Anthropic credential is available")
    log.info("worker started with extractor=%s", extractor.name)
    while not stop.is_set():
        try:
            busy = process_one(extractor)
        except Exception as e:  # e.g. the database is restarting
            log.error("worker loop error: %s", type(e).__name__)
            busy = False
        if not busy:
            stop.wait(1)


if __name__ == "__main__":
    main()
