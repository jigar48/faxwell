import io
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import anthropic
import pytest
from PIL import Image, ImageDraw
from reportlab.pdfgen import canvas

from app.config import Settings
from app.extraction import (
    Box,
    ClaudeExtractor,
    DocumentOut,
    ExtractionRefused,
    FieldOut,
    RetryableExtractionError,
    RulesExtractor,
    _system_prompt,
)
from app.rendering import UnreadableDocument, fit_size, render, sniff
from app.samples import generate


class FakeMessages:
    def __init__(self, out, stop="end_turn"):
        self.out, self.stop, self.calls = out, stop, []

    def parse(self, **kw):
        self.calls.append(kw)
        if isinstance(self.out, Exception):
            raise self.out
        return SimpleNamespace(stop_reason=self.stop, parsed_output=self.out, model="m",
                               usage=SimpleNamespace(input_tokens=1_000_000, output_tokens=100_000))


def claude(tmp_path, out, stop="end_turn"):
    Image.new("RGB", (1000, 500)).save(tmp_path / "p.png")
    messages = FakeMessages(out, stop)
    extractor = ClaudeExtractor(Settings(), client=SimpleNamespace(beta=SimpleNamespace(messages=messages)))
    return messages, lambda: extractor.extract(None, "", [tmp_path / "p.png"], [{"width": 1000, "height": 500}])


def field(name, value="x", confidence="high", page=1, box=None):
    corners = box and Box(**dict(zip(("x0", "y0", "x1", "y1"), box, strict=True)))
    return FieldOut(name=name, value=value, confidence=confidence, page=page, box=corners)


def doc(*fields, kind="new_prescription"):
    return DocumentOut(document_type=kind, document_type_confidence="high", multiple_items=False, fields=list(fields))


def test_claude_result_is_mapped(tmp_path):
    messages, go = claude(tmp_path, doc(
        field("drug_name", "Metformin", box=(100, 50, 300, 100)),
        field("rx_number", "77"),                          # not part of this document type
        field("patient_name", " "),                        # blank
        field("strength", "5 mg", page=9, box=(1, 1, 2, 2)),  # page that doesn't exist
        field("quantity", "30"), field("quantity", "60"),  # conflicting answers
        field("refills", "1", box=(300, 1, 100, 2))))      # inverted box
    r = go()
    assert set(r.fields) == {"drug_name", "strength", "quantity", "refills"}
    assert r.fields["drug_name"].box == [0.1, 0.1, 0.3, 0.2]
    assert r.fields["strength"].page is None and r.fields["strength"].box is None
    assert r.fields["quantity"].confidence == "low"
    assert r.fields["refills"].box is None
    assert r.cost_usd == pytest.approx(6.0)
    call = messages.calls[0]
    image = next(b for b in call["messages"][0]["content"] if b["type"] == "image")
    assert image["transformations"] == {"oversized_image": "error"}
    assert "1000x500" in call["messages"][0]["content"][0]["text"]


def test_claude_failures_are_classified(tmp_path):
    with pytest.raises(ExtractionRefused):
        claude(tmp_path, None, "refusal")[1]()
    for stop in ("max_tokens", "schema_enforcement_failed"):
        with pytest.raises(RetryableExtractionError):
            claude(tmp_path, None, stop)[1]()
    with pytest.raises(RetryableExtractionError) as e:
        claude(tmp_path, ValueError("Jane Doe 1980"))[1]()
    assert "Jane" not in str(e.value) and e.value.__suppress_context__


def test_real_sdk_sends_and_parses_the_request(tmp_path):
    """Runs the real SDK against a local server, so a renamed parameter or bad schema shows up here."""
    seen = {}
    reply = doc(field("drug_name", "Metformin", box=(100, 50, 300, 100))).model_dump_json()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.update(body=json.loads(self.rfile.read(int(self.headers["content-length"]))), beta=self.headers["anthropic-beta"])
            body = json.dumps({
                "id": "msg_1", "type": "message", "role": "assistant", "model": "test-model", "stop_reason": "end_turn",
                "stop_sequence": None, "content": [{"type": "text", "text": reply}],
                "usage": {"input_tokens": 10, "output_tokens": 5}}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Image.new("RGB", (1000, 500)).save(tmp_path / "p.png")
    client = anthropic.Anthropic(api_key="test", base_url=f"http://127.0.0.1:{server.server_port}", max_retries=0)
    result = ClaudeExtractor(Settings(), client).extract(None, "", [tmp_path / "p.png"], [{"width": 1000, "height": 500}])
    server.shutdown()
    assert result.fields["drug_name"].value == "Metformin" and result.input_tokens == 10
    body = seen["body"]
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in seen["beta"]
    assert body["output_config"]["effort"] == "medium"
    schema = body["output_config"]["format"]["schema"]
    assert set(schema["required"]) == {"document_type", "document_type_confidence", "multiple_items", "fields"}
    assert body["messages"][0]["content"][1]["transformations"] == {"oversized_image": "error"}


def test_prompt_lists_every_field_once():
    assert _system_prompt().count("- rx_number:") == 1


def test_rules_reads_known_layouts_and_nothing_else(tmp_path):
    for sample in generate(12):
        (tmp_path / "f").write_bytes(sample.data)
        r = RulesExtractor().extract(tmp_path / "f", sniff(sample.data), [], [])
        if sample.scanned or sample.layout == "letter":
            assert r.fields == {}
        else:
            assert r.doc_type == sample.doc_type and set(r.fields) == set(sample.fields)
            assert all(0 <= v <= 1 for f in r.fields.values() for v in f.box)


def test_fit_size_matches_documented_examples():
    assert fit_size(800, 600) == (800, 600)
    w, h = fit_size(1700, 2200)
    assert -(-w // 28) * -(-h // 28) <= 4784 and h > 2100


def test_multi_page_tiff_and_page_limit(tmp_path):
    frames = [Image.new("1", (400, 500), 1) for _ in range(3)]
    ImageDraw.Draw(frames[1]).line((0, 0, 400, 500))
    buf = io.BytesIO()
    frames[0].save(buf, "TIFF", save_all=True, append_images=frames[1:])
    (tmp_path / "f").write_bytes(buf.getvalue())
    assert len(render(tmp_path / "f", "image/tiff", tmp_path, 10)) == 3
    with pytest.raises(UnreadableDocument, match="more than 2 pages"):
        render(tmp_path / "f", "image/tiff", tmp_path, 2)


def test_pdf_page_limit(tmp_path):
    pdf = canvas.Canvas(str(tmp_path / "f"))
    for _ in range(3):
        pdf.showPage()
    pdf.save()
    assert len(render(tmp_path / "f", "application/pdf", tmp_path, 3)) == 3
    with pytest.raises(UnreadableDocument, match="more than 2 pages"):
        render(tmp_path / "f", "application/pdf", tmp_path, 2)


def test_damaged_files(tmp_path):
    (tmp_path / "f").write_bytes(b"%PDF-1.7 nope")
    with pytest.raises(UnreadableDocument):
        render(tmp_path / "f", "application/pdf", tmp_path, 10)
    (tmp_path / "f").write_bytes(b"\x89PNG\r\n\x1a\nnope")
    with pytest.raises(UnreadableDocument):
        render(tmp_path / "f", "image/png", tmp_path, 10)
