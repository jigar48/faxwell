import hashlib
import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from app import worker
from app.config import Settings
from app.extraction import ExtractedField, Extraction, RulesExtractor
from app.main import app
from app.models import AuditEvent, Document, Job
from app.samples import bad_npi_sample, generate
from app.service import now

from .conftest import API_KEY, PASSWORD

FORM, GRID = (s.data for s in generate(2))
BEARER = {"authorization": f"Bearer {API_KEY}"}


class Stub:
    name = "stub"

    def __init__(self, result):
        self.result = result

    def extract(self, *a):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def approve(client, doc, **kw):
    return client.post(f"/api/documents/{doc['id']}/approve", json={"version": doc["version"], **kw})


def patch(client, doc, **kw):
    return client.patch(f"/api/documents/{doc['id']}", json={"version": doc["version"], **kw})


def test_happy_path_to_records_feed(client, intake, db):
    doc = intake(FORM)
    assert doc["status"] == "needs_review" and doc["issues"] == []
    assert client.get(f"/api/documents/{doc['id']}/pages/1").headers["content-type"] == "image/png"
    assert client.get(f"/api/documents/{doc['id']}/pages/2").status_code == 404
    assert approve(client, doc).json()["status"] == "approved"

    anon = TestClient(app)
    feed = anon.get("/api/v1/records", headers=BEARER).json()
    assert feed["records"][0]["id"] == doc["id"] and feed["next_after"] == 1
    assert feed["records"][0]["fields"] == generate(1)[0].fields
    assert anon.get("/api/v1/records?after=1", headers=BEARER).json() == {"records": [], "next_after": 1}
    actions = list(db.scalars(select(AuditEvent.action).where(AuditEvent.document_id == doc["id"]).order_by(AuditEvent.id)))
    assert actions == ["document.received", "document.extracted", "document.viewed", "document.approved"]


def test_wrong_npi_blocks_until_fixed(client, intake):
    doc = intake(bad_npi_sample().data)
    assert [i["code"] for i in doc["issues"]] == ["bad_npi"]
    assert client.get("/api/documents").json()["documents"][0]["errors"] == 1
    assert approve(client, doc).status_code == 422
    doc = patch(client, doc, values={"prescriber_npi": "1234 567 893"}).json()
    assert doc["issues"] == []
    assert approve(client, doc).status_code == 200


def test_uncertain_fields_need_individual_confirmation(client, intake):
    fields = {k: ExtractedField(v, "medium" if k == "drug_name" else "high") for k, v in generate(1)[0].fields.items()}
    doc = intake(FORM, extractor=Stub(Extraction("new_prescription", "high", fields=fields)))
    assert [f["name"] for f in doc["fields"] if f["needs_check"]] == ["drug_name"]
    assert approve(client, doc).status_code == 422
    doc = patch(client, doc, verify=["drug_name"]).json()
    assert approve(client, doc).status_code == 200


def test_multiple_prescriptions_block(client, intake):
    fields = {k: ExtractedField(v, "high") for k, v in generate(1)[0].fields.items()}
    doc = intake(FORM, extractor=Stub(Extraction("new_prescription", "high", multiple_items=True, fields=fields)))
    assert approve(client, doc).status_code == 422
    doc = patch(client, doc, single_item=True).json()
    assert approve(client, doc).status_code == 200


def test_duplicates_must_be_acknowledged(client, intake):
    first, second = intake(FORM), intake(FORM)
    warning = next(i for i in second["issues"] if i["severity"] == "warning")
    assert warning["code"] == f"duplicate:{first['id']}"
    assert approve(client, second).status_code == 422
    assert approve(client, second, acknowledged=[warning["code"]]).status_code == 200


def test_stale_version_is_refused(client, intake):
    doc = intake(FORM)
    assert patch(client, doc, values={"refills": "2"}).status_code == 200
    assert patch(client, doc, values={"refills": "3"}).status_code == 409
    assert approve(client, doc).status_code == 409


def test_decided_documents_are_frozen(client, intake):
    doc = intake(FORM)
    doc = client.post(f"/api/documents/{doc['id']}/reject", json={"version": doc["version"], "reason": "Wrong pharmacy"}).json()
    assert doc["status"] == "rejected"
    assert patch(client, doc, values={"refills": "3"}).status_code == 409


def test_retype_and_manual_entry(client, intake):
    doc = intake(generate(3)[2].data)  # letter layout: typed right, nothing read
    doc = patch(client, doc, doc_type="refill_request").json()
    assert "rx_number" in {f["name"] for f in doc["fields"]}
    doc = patch(client, doc, values={k: v for k, v in generate(2)[1].fields.items()}).json()
    assert doc["issues"] == [] and approve(client, doc).status_code == 200


def test_roles_and_auth(as_role, intake):
    doc = intake(FORM)
    viewer = as_role("viewer")
    assert viewer.get(f"/api/documents/{doc['id']}").status_code == 200
    assert patch(viewer, doc, values={"refills": "3"}).status_code == 403
    assert viewer.post("/api/documents", files={"file": ("a", FORM)}).status_code == 403
    assert viewer.get("/api/audit").status_code == 403
    assert as_role("admin").get("/api/audit").status_code == 200
    anon = TestClient(app)
    for path in ("/api/documents", f"/api/documents/{doc['id']}", f"/api/documents/{doc['id']}/pages/1", "/api/insights"):
        assert anon.get(path).status_code == 401
    assert anon.get("/api/v1/records").status_code == 401
    assert anon.get("/api/v1/records", headers={"authorization": "Bearer "}).status_code == 401


def test_cross_site_requests_and_logout(as_role):
    c = as_role("reviewer")
    assert c.post("/api/documents", files={"file": ("a", FORM)}, headers={"x-requested-with": ""}).status_code == 403
    token = c.cookies["faxwell_session"]
    c.post("/api/logout")
    assert TestClient(app, cookies={"faxwell_session": token}).get("/api/me").status_code == 401


def test_login_throttle():
    c = TestClient(app)
    tries = [c.post("/api/login", json={"email": "viewer@example.com", "password": "no"}).status_code for _ in range(11)]
    assert tries == [401] * 10 + [429]
    assert c.post("/api/login", json={"email": "viewer@example.com", "password": PASSWORD}).status_code == 429


def test_upload_limits(client):
    assert client.post("/api/documents", files={"file": ("a.pdf", b"MZ not a pdf")}).status_code == 415
    assert client.post("/api/documents", files={"file": ("a.pdf", b"%PDF-" + b"0" * 1024 * 1024)}).status_code == 413


def test_unreadable_file_fails_at_once(client, intake):
    doc = intake(b"%PDF-1.7 broken")
    assert doc["status"] == "failed" and "damaged" in doc["error"]
    assert client.post(f"/api/documents/{doc['id']}/manual").status_code == 409
    assert client.post(f"/api/documents/{doc['id']}/retry").json()["status"] == "queued"


def test_transient_errors_retry_then_fail(client, intake, db):
    stub = Stub(TimeoutError("Jane Doe"))
    doc = intake(FORM, extractor=stub)
    for _ in range(4):
        assert client.get(f"/api/documents/{doc['id']}").json()["status"] == "processing"
        assert not worker.process_one(stub)  # still backing off
        db.execute(update(Job).values(run_after=now()))
        db.commit()
        assert worker.process_one(stub)
    doc = client.get(f"/api/documents/{doc['id']}").json()
    assert doc["status"] == "failed" and "Jane" not in doc["error"]
    assert db.scalar(select(Job.last_error)) == "TimeoutError"
    assert client.post(f"/api/documents/{doc['id']}/manual").json()["status"] == "needs_review"


def test_crashed_worker_is_recovered_and_late_result_dropped(client, db):
    client.post("/api/documents", files={"file": ("a.pdf", FORM)})

    class Slow(RulesExtractor):
        """While this worker is busy its lease expires and a second worker finishes the job."""
        def extract(self, *a):
            db.execute(update(Job).values(locked_until=now() - timedelta(seconds=1)))
            db.commit()
            assert worker.process_one(RulesExtractor())
            return Extraction("junk", "high")

    worker.process_one(Slow())
    assert db.scalar(select(Document.doc_type)) == "new_prescription"
    assert db.scalar(select(Job.status)) == "done"


def test_parallel_workers_take_each_job_once(client, db):
    for s in generate(6):
        client.post("/api/documents", files={"file": (s.filename, s.data)})
    with ThreadPoolExecutor(4) as pool:
        assert sum(pool.map(lambda _: worker.process_one(RulesExtractor()), range(10))) == 6
    assert set(db.scalars(select(Job.attempts))) == {1}


def test_parallel_approvals_get_gapless_numbers(client, intake, db):
    docs = [intake(s.data) for s in generate(8) if s.layout != "letter" and not s.scanned]
    with ThreadPoolExecutor(4) as pool:
        assert {r.status_code for r in pool.map(lambda d: approve(client, d), docs)} == {200}
    assert sorted(db.scalars(select(Document.record_seq))) == list(range(1, len(docs) + 1))


def test_webhook_is_signed(client, intake, monkeypatch):
    approve(client, intake(FORM))
    sent = {}

    def post(url, content, headers, timeout):
        sent.update(url=url, body=content, headers=headers)
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(worker.httpx, "post", post)
    assert worker.process_one(RulesExtractor())
    expected = hmac.new(b"test-webhook-secret-0123456789", sent["headers"]["x-faxwell-timestamp"].encode() + b"." + sent["body"],
                        hashlib.sha256).hexdigest()
    assert sent["headers"]["x-faxwell-signature"] == f"v1={expected}"
    assert json.loads(sent["body"])["sequence"] == 1


def test_audit_log_cannot_be_changed(client, db):
    for sql in ("UPDATE audit_events SET actor = 'x'", "DELETE FROM audit_events", "TRUNCATE audit_events"):
        with pytest.raises(DBAPIError, match="append-only"):
            db.execute(text(sql))
        db.rollback()


def test_insights_count_corrections(client, intake):
    doc = intake(FORM)
    approve(client, patch(client, doc, values={"refills": "9"}).json())
    data = client.get("/api/insights").json()
    assert data["approved"] == 1 and data["fields"][0]["label"] == "Refills" and data["fields"][0]["accuracy"] == 0
    assert data["field_accuracy"] == pytest.approx(1 - 1 / len(doc["fields"]))


def test_ingest_api():
    r = TestClient(app).post("/api/v1/documents", files={"file": ("../../etc/x.pdf", FORM)}, headers=BEARER)
    assert r.status_code == 201


def test_unsafe_production_settings_are_refused():
    ok = dict(environment="production", cookie_secure=True, extractor="claude", webhook_url="", integration_api_key="")
    Settings(**ok)
    for bad in ({"cookie_secure": False}, {"extractor": "rules"}, {"integration_api_key": "short"},
                {"webhook_url": "http://x", "webhook_secret": "s" * 24}, {"webhook_url": "https://x", "webhook_secret": ""}):
        with pytest.raises(ValueError):
            Settings(**{**ok, **bad})
