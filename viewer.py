"""Review the synthetic intake forms in a local browser."""

from html import escape
from pathlib import Path

import streamlit as st

from app.extract import extract_offline
from app.schema import IntakeForm
from app.validate import FieldResult, document_status, validate

ROOT = Path(__file__).resolve().parent
SAMPLES = {
    "01_clean.png": "Clean intake form",
    "02_stale.png": "Older incident form",
    "03_messy.png": "Messy intake form",
}
SEVERITY_LABELS = {"ok": "Clear", "warn": "Warning", "error": "Error"}


def field_card(result: FieldResult) -> str:
    """Display a value with its review reasons and original text when changed."""
    value = result.normalized if result.normalized is not None else "—"
    detail_lines = [escape(message) for message in result.messages]
    if result.value is not None and result.normalized != result.value:
        detail_lines.append(f"<strong>As extracted</strong> {escape(result.value)}")
    if result.note:
        detail_lines.append(f"<strong>Fixture note</strong> {escape(result.note)}")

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


def main() -> None:
    st.set_page_config(page_title="Document Extractor", layout="wide")
    st.html(f"<style>{(ROOT / 'viewer.css').read_text(encoding='utf-8')}</style>")
    st.html(
        """
        <header class="viewer-banner">
          <div>
            <h1>Document Extractor</h1>
            <p>Review extracted fields alongside the source form.</p>
          </div>
          <span class="mode-label">Offline fixture demo</span>
        </header>
        """
    )

    source_column, result_column = st.columns([5, 6], gap="large")
    with source_column:
        with st.container(border=True, key="source_panel"):
            st.subheader("Source form")
            filename = st.selectbox(
                "Sample form", tuple(SAMPLES), index=2, format_func=SAMPLES.__getitem__,
                key="sample",
            )
            path = ROOT / "samples" / filename
            if not path.is_file():
                st.error("The selected sample image is missing.")
                st.stop()
            st.image(str(path), caption=filename, width="stretch")

    with result_column:
        with st.container(border=True, key="review_panel"):
            st.subheader("Field review")
            try:
                fields, _ = extract_offline(path)
                form = IntakeForm.model_validate(fields)
                results = validate(form.model_dump())
            except (OSError, RuntimeError, ValueError, KeyError):
                st.error("The saved extraction for this sample could not be loaded.")
                st.stop()

            flagged = [result for result in results if result.needs_review]
            clear_count = len(results) - len(flagged)
            status = document_status(results)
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
            if status == "auto_accepted" and not visible:
                st.success("No fields need review. Select All fields to see the values.")
            else:
                st.html(
                    '<div class="field-list">'
                    + "".join(field_card(result) for result in visible)
                    + "</div>"
                )


if __name__ == "__main__":
    main()
