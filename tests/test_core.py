import csv
import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import export
import pubmed
from summarize import Metric, Summary, is_supported, key_sentences, once_each

XML = b"""<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>1</PMID><Article>
<Journal><ISOAbbreviation>J Test</ISOAbbreviation><JournalIssue><PubDate><Year>2026</Year><Month>Nov</Month></PubDate></JournalIssue></Journal>
<ArticleTitle>Fetal <i>RHD</i> testing</ArticleTitle>
<Abstract><AbstractText Label="RESULTS">We tested 1,204 pregnant women. Sensitivity was 99.5% (95% CI 98.1-99.9).</AbstractText></Abstract>
<AuthorList><Author><LastName>M\xc3\xbcller</LastName><Initials>A</Initials></Author></AuthorList>
</Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"""
SOURCE = "We tested 1,204 pregnant women. Sensitivity was 99.5% (95% CI 98.1\u201399.9)."


def test_query():
    assert pubmed.build_query(["fetal RhD", "", "a AND b"]) == '"fetal RhD"[Title/Abstract] OR (a AND b)'
    assert pubmed.search([" "], 30, 5) == ([], 0)


def test_parse_keeps_italic_text_and_accents():
    paper = pubmed.parse_papers(XML)[0]
    assert (paper.title, paper.date, paper.authors) == ("Fetal RHD testing", "2026-11", ["Müller A"])


def test_key_sentences_keep_decimals_whole():
    found = key_sentences(SOURCE)
    assert found["Sample and group sizes"] == ["We tested 1,204 pregnant women."]
    assert "99.5%" in found["Sensitivity"][0]
    assert key_sentences("Sensitivity was good.") == {}


def test_repeated_sentence_is_listed_once():
    assert once_each({"PPV": ["a", "b"], "NPV": ["a"]}) == [("PPV, NPV", "a"), ("PPV", "b")]


def test_comparison_after_vs_stays_in_one_sentence():
    text = "NIPT showed higher sensitivity (96.2% vs. 72.9%) and specificity (99.9% vs. 95.6%). Next one."
    assert key_sentences(text)["Specificity"] == [text.removesuffix(" Next one.")]


@pytest.mark.parametrize("text,ok", [
    ("The 2025 pregnancy was terminated.", False),
    ("Cells from trisomy 21 pregnancies were elevated.", False),
    ("A total of 278 singleton pregnant women were included.", True),
    ("We analyzed 10,501 singleton pregnancies.", True),
    ("Plasma from RhD-negative women (n = 73) was tested.", True),
])
def test_sample_size_detection(text, ok):
    assert ("Sample and group sizes" in key_sentences(text)) is ok


@pytest.mark.parametrize("claim,quote,ok", [
    ("99.5% 98.1-99.9", "sensitivity was 99.5% (95% CI 98.1-99.9)", True),
    ("1204", "We tested 1,204 pregnant women.", True),
    ("98.5%", "Sensitivity was 99.5%", False),        # number not in the quote
    ("99.9%", "Specificity was 99.9%", False),        # invented quote
    ("99.5%", None, False),
])
def test_quote_check(claim, quote, ok):
    assert is_supported(claim, quote, SOURCE) is ok


def test_export_flags_unsupported_figures():
    summary = Summary(study_design=None, sample_size="1,204", sample_size_quote="We tested 1,204 pregnant women.",
                      population="Not reported", follow_up_or_attrition=None, caveats=["c"], takeaways=["t"],
                      metrics=[Metric(name="PPV", condition=None, value="80%", confidence_interval=None,
                                      source_quote="PPV was 80%")])
    result = dict(title="Müller", date="2026", journal="J", link="", method="AI", text=SOURCE,
                  summary=summary, sentences=None)
    raw = export.to_csv([result])
    assert raw.startswith(b"\xef\xbb\xbf")
    checks = {r["Section"]: r["Check"] for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))}
    assert checks["Sample size"] == "Found in paper" and checks["PPV"] == "Check manually"
    assert "[Check manually]" in export.to_markdown([result])


def test_schema_is_strict():
    schema = Summary.model_json_schema()
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"])
