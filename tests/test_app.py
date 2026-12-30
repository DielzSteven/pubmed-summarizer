"""Run the real screen without a browser. Skipped when Streamlit is not installed."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
pytest.importorskip("streamlit")
import streamlit as st
from streamlit.testing.v1 import AppTest

import pubmed
import summarize
from test_core import SOURCE, make_summary

PAPER = pubmed.Paper("1", "Fetal RHD testing", ["Müller A"], "J Test", "2026-11", SOURCE)


@pytest.fixture
def app(monkeypatch):
    """The app with a stand-in PubMed and the first paper ticked."""
    st.cache_data.clear()
    st.cache_resource.clear()
    monkeypatch.setattr(pubmed, "search", lambda terms, days, limit: ([PAPER], 1))
    real = st.dataframe

    def ticked(data, **options):
        shown = real(data, **options)
        return SimpleNamespace(selection=SimpleNamespace(rows=[0])) if "on_select" in options else shown
    monkeypatch.setattr(st, "dataframe", ticked)
    return AppTest.from_file(str(Path(__file__).parents[1] / "app.py"), default_timeout=30)


def press(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


def words(app):
    return " ".join(e.value for kind in (app.markdown, app.text, app.caption, app.warning, app.error) for e in kind)


def test_first_visit_shows_papers_and_a_finished_example(app):
    app.run()
    assert not app.exception
    assert "Showing 1 of 1 matching papers" in words(app)
    assert "Maternal Malignancies" in words(app) and "CC BY" in words(app)


def test_key_sentences(app):
    app.run()
    press(app, "Summarize 1 selected")
    assert "Sensitivity was 99.5%" in words(app)


def test_ai_needs_a_key_then_works(app, monkeypatch):
    calls = []
    monkeypatch.setattr(summarize, "summarize_with_ai", lambda *a: calls.append(a) or make_summary())
    app.run()
    app.radio[0].set_value("AI summary").run()
    assert "Enter an API key" in words(app)
    app.text_input(key="key_Google Gemini").set_value("my-key").run()
    press(app, "Summarize 1 selected")
    assert calls == [(SOURCE, "Google Gemini", "my-key", "gemini-3.8-flash")]
    assert "1,204 women" in words(app) and "my-key" not in words(app)


def test_free_tries_run_out(app, monkeypatch):
    monkeypatch.setattr(summarize, "summarize_with_ai", lambda *a: make_summary())
    app.secrets["demo"] = {"provider": "Groq", "api_key": "owner-key"}
    app.run()
    for _ in range(3):
        press(app, "Summarize 1 selected")
        assert "free tries" not in " ".join(e.value for e in app.error)
    press(app, "Summarize 1 selected")
    assert "used your free tries" in app.error[0].value
    assert "owner-key" not in words(app)
