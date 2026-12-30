import csv
import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import export
import pubmed
from summarize import Fact, Metric, Population, Summary, is_supported, key_sentences, once_each, strict_schema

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


def test_quote_check_copes_with_pdf_and_journal_quirks():
    assert is_supported("99.5%", "sensitivity was 99.5%", "The sensi-tivity was 99\u00b75% overall")
    assert is_supported("12,345", "12 345 women; n = 12345", "12 345 women; n = 12345")
    assert not is_supported("5%", "sensitivity was 99.5%", "sensitivity was 99.5%")


def make_summary(**changes):
    parts = dict(study_design=Fact(value=None, source_quote=None),
                 sample_size=Fact(value="1,204 women", source_quote="We tested 1,204 pregnant women."),
                 population=Population(value="Not reported", source_quote=None),
                 follow_up_or_attrition=Fact(value=None, source_quote=None),
                 caveats=["Only 1,204 women."], takeaways=["Good", "About 1 in 300 missed", "Fine"],
                 metrics=[Metric(name="PPV", condition="RhD", value="80%", confidence_interval=None,
                                 source_quote="PPV was 80%")])
    return Summary(**{**parts, **changes})


def make_result(**changes):
    return {**dict(title="Müller", authors="Müller A", date="2026", journal="J", link="", method="AI",
                   text=SOURCE, summary=make_summary(), sentences=None), **changes}


def test_export_flags_unsupported_figures():
    raw = export.to_csv([make_result()])
    assert raw.startswith(b"\xef\xbb\xbf")
    found = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    checks = {r["Finding"]: r["Check"] for r in found}
    assert checks["1,204 women"] == export.FOUND and checks["80%"] == export.MANUAL
    assert checks["Only 1,204 women."] == ""
    assert checks["About 1 in 300 missed"] == export.MANUAL  # a number the paper never gives
    assert found[0]["Authors"] == "Müller A"
    assert "**PPV (RhD):** 80% _[Check manually]_" in export.to_markdown([make_result()])


def test_csv_cannot_smuggle_in_a_formula():
    assert b"'=HYPERLINK" in export.to_csv([make_result(title="=HYPERLINK(1)")])


def test_schema_suits_every_provider():
    def walk(node):
        assert "$ref" not in node and "anyOf" not in node
        if node["type"] == "object":
            assert node["additionalProperties"] is False
            assert set(node["required"]) == set(node["properties"])
            for child in node["properties"].values():
                walk(child)
        elif node["type"] == "array":
            walk(node["items"])
    walk(strict_schema())


def test_saved_example_matches_its_paper():
    saved = json.loads((Path(__file__).parents[1] / "example.json").read_text(encoding="utf-8"))
    result = {**saved, "sentences": None, "summary": Summary.model_validate(saved["summary"])}
    assert export.MANUAL not in {r["Check"] for r in export.rows(result)}
    assert len(result["summary"].takeaways) == 3
