from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
from pypdf import PdfWriter
import pytest

from app.extract import MAX_PAGES, extract_offline, prepare_upload


ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"


def make_pdf(pages: int) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=120, height=150)
    with BytesIO() as buffer:
        writer.write(buffer)
        return buffer.getvalue()


@pytest.mark.parametrize(("filename", "format"), [("form.PNG", "PNG"), ("form.jpg", "JPEG")])
def test_prepare_upload_validates_supported_image_bytes(filename, format):
    with Image.new("RGB", (100, 100), color="white") as image, BytesIO() as buffer:
        image.save(buffer, format=format)
        data = buffer.getvalue()

    assert prepare_upload(filename, data) == [data]
    with pytest.raises(ValueError, match="readable"):
        prepare_upload(filename, b"not an image")


def test_prepare_upload_renders_all_pdf_pages_or_rejects_the_file():
    pages = prepare_upload("intake.pdf", make_pdf(2))

    assert len(pages) == 2
    assert all(page.startswith(b"\x89PNG\r\n\x1a\n") for page in pages)
    with pytest.raises(ValueError, match=f"1 to {MAX_PAGES} pages"):
        prepare_upload("intake.pdf", make_pdf(MAX_PAGES + 1))
    with pytest.raises(ValueError, match="readable PDF"):
        prepare_upload("intake.pdf", b"not a PDF")


def test_viewer_extracts_on_click_and_clears_results_when_the_upload_changes(monkeypatch):
    pytest.importorskip("streamlit", minversion="1.68.0")
    from streamlit.testing.v1 import AppTest

    fixture, _ = extract_offline(SAMPLES / "03_messy.png")
    requests = []

    def create_message(**request):
        requests.append(request)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(fixture))],
            usage=SimpleNamespace(input_tokens=10, output_tokens=10),
        )

    def make_client(**_kwargs):
        return SimpleNamespace(messages=SimpleNamespace(create=create_message))

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-placeholder")
    monkeypatch.setattr("anthropic.Anthropic", make_client)

    app = AppTest.from_file(str(ROOT / "viewer.py"), default_timeout=30).run()
    assert app.radio(key="source_mode").value == "Sample forms"
    app.radio(key="source_mode").set_value("Upload a form").run()
    assert not app.exception

    image = (SAMPLES / "03_messy.png").read_bytes()
    app.file_uploader(key="intake_upload").upload("intake.png", image, "image/png").run()
    assert app.button(key="extract_fields").label == "Extract fields"
    assert not requests

    app.button(key="extract_fields").click().run()
    assert not app.exception
    assert len(app.session_state["upload_results"]) == 13
    assert len(requests) == 1

    app.radio(key="field_filter").set_value("All fields").run()
    assert len(requests) == 1

    replacement = (SAMPLES / "01_clean.png").read_bytes()
    app.file_uploader(key="intake_upload").upload("intake.png", replacement, "image/png").run()
    assert "upload_results" not in app.session_state
    assert len(requests) == 1
    assert not app.exception
