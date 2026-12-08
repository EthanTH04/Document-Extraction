"""Review sample or uploaded intake forms in a local browser."""

import os
from html import escape
from pathlib import Path

import streamlit as st
from anthropic import APIError, AuthenticationError, RateLimitError

from app.extract import (
    MAX_PAGES,
    MAX_UPLOAD_MB,
    UPLOAD_TYPES,
    extract_images,
    extract_offline,
    prepare_upload,
)
from app.schema import IntakeForm
from app.validate import FieldResult, document_status, validate

ROOT = Path(__file__).resolve().parent
SAMPLES = {
    "01_clean.png": "Clean intake form",
    "02_stale.png": "Older incident form",
    "03_messy.png": "Messy intake form",
}
SEVERITY_LABELS = {"ok": "Clear", "warn": "Warning", "error": "Error"}
SAMPLE_MODE = "Sample forms"
UPLOAD_MODE = "Upload a form"


def field_card(result: FieldResult, note_label: str) -> str:
    """Display a value with its review reasons and original text when changed."""
    value = result.normalized if result.normalized is not None else "—"
    detail_lines = [escape(message) for message in result.messages]
    if result.value is not None and result.normalized != result.value:
        detail_lines.append(f"<strong>As extracted</strong> {escape(result.value)}")
    if result.note:
        detail_lines.append(f"<strong>{note_label}</strong> {escape(result.note)}")

    status = SEVERITY_LABELS[result.severity]
    contents = (
        f'<span class="field-label">{escape(result.label)}</span>'
        f'<span class="field-badge severity-{result.severity}">{status}</span>'
        f'<span class="field-value">{escape(value)}</span>'
    )
    if not detail_lines:
        return f'<div class="review-field"><div class="field-row">{contents}</div></div>'

    details = "".join(f"<p>{line}</p>" for line in detail_lines)
    return (
        f'<details class="review-field has-reasons">'
        f'<summary class="field-row">{contents}</summary>'
        f'<div class="field-reasons">{details}</div></details>'
    )


def sample_results() -> list[FieldResult]:
    filename = st.selectbox(
        "Sample form", tuple(SAMPLES), index=2, format_func=SAMPLES.__getitem__, key="sample",
    )
    path = ROOT / "samples" / filename
    if not path.is_file():
        st.error("The selected sample image is missing.")
        st.stop()
    st.image(str(path), caption=filename, width="stretch")
    try:
        fields, _ = extract_offline(path)
        return validate(IntakeForm.model_validate(fields).model_dump())
    except (OSError, RuntimeError, ValueError, KeyError):
        st.error("The saved extraction for this sample could not be loaded.")
        st.stop()


def clear_upload() -> None:
    for key in ("upload_pages", "upload_results", "upload_preview_page"):
        st.session_state.pop(key, None)


def uploaded_results() -> list[FieldResult] | None:
    file = st.file_uploader(
        "Intake form", type=UPLOAD_TYPES, max_upload_size=MAX_UPLOAD_MB,
        help=f"PDFs may contain up to {MAX_PAGES} pages.",
        key="intake_upload", on_change=clear_upload,
    )
    if file is None:
        return None

    if "upload_pages" not in st.session_state:
        try:
            st.session_state.upload_pages = prepare_upload(file.name, file.getvalue())
        except ValueError as error:
            st.error(str(error))
            return None

    pages = st.session_state.upload_pages
    has_key = bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())
    if has_key:
        st.caption("Extract fields sends this form to Claude.")
    else:
        st.info("Set ANTHROPIC_API_KEY in your terminal and restart the viewer to enable live extraction.")

    if st.button("Extract fields", type="primary", disabled=not has_key, key="extract_fields"):
        st.session_state.pop("upload_results", None)
        try:
            with st.spinner("Extracting and validating fields…"):
                fields, _ = extract_images(pages)
                st.session_state.upload_results = validate(IntakeForm.model_validate(fields).model_dump())
        except AuthenticationError:
            st.error("Claude could not authenticate. Check the API key and restart the viewer.")
        except RateLimitError:
            st.error("Claude is rate limited. Wait a moment and try again.")
        except APIError:
            st.error("Claude could not process the form. Check your connection or API access and try again.")
        except (KeyError, RuntimeError, ValueError):
            st.error("The extraction did not return valid intake fields. Try again with a clearer form.")

    page = 1
    if len(pages) > 1:
        page = st.selectbox("Preview page", range(1, len(pages) + 1), key="upload_preview_page")
    st.image(pages[page - 1], caption=f"Page {page} of {len(pages)}", width="stretch")
    return st.session_state.get("upload_results")


def show_review(results: list[FieldResult], note_label: str) -> None:
    flagged = [result for result in results if result.needs_review]
    clear_count = len(results) - len(flagged)
    st.html(
        f'<div class="review-summary">'
        f'<div><strong>{len(results)}</strong><span>Total fields</span></div>'
        f'<div><strong>{len(flagged)}</strong><span>Need review</span></div>'
        f'<div><strong>{clear_count}</strong><span>Clear</span></div>'
        f'</div>'
    )
    show = st.radio(
        "Fields to show", ("Needs review", "All fields"), horizontal=True,
        label_visibility="collapsed", key="field_filter",
    )
    visible = flagged if show == "Needs review" else results
    if document_status(results) == "auto_accepted" and not visible:
        st.success("No fields need review. Select All fields to see the values.")
    else:
        st.html(
            '<div class="field-list">'
            + "".join(field_card(result, note_label) for result in visible)
            + "</div>"
        )


def main() -> None:
    st.set_page_config(page_title="Document Extractor", layout="wide")
    st.html(f"<style>{(ROOT / 'viewer.css').read_text(encoding='utf-8')}</style>")
    mode_label = (
        "Live Claude extraction"
        if st.session_state.get("source_mode") == UPLOAD_MODE
        else "Offline fixture demo"
    )
    st.html(
        f"""
        <header class="viewer-banner">
          <div>
            <h1>Document Extractor</h1>
            <p>Review extracted fields alongside the source form.</p>
          </div>
          <span class="mode-label">{mode_label}</span>
        </header>
        """
    )

    source = st.radio(
        "Form source", (SAMPLE_MODE, UPLOAD_MODE), horizontal=True,
        key="source_mode", on_change=clear_upload,
    )
    source_column, result_column = st.columns([5, 6], gap="large")
    with source_column, st.container(border=True, key="source_panel"):
        st.subheader("Source form")
        results = sample_results() if source == SAMPLE_MODE else uploaded_results()

    with result_column, st.container(border=True, key="review_panel"):
        st.subheader("Field review")
        if results is None:
            st.info("Choose an intake form and extract its fields to start the review.")
        else:
            note_label = "Fixture note" if source == SAMPLE_MODE else "Model note"
            show_review(results, note_label)


if __name__ == "__main__":
    main()
