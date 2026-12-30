import io
import sys
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

sys.path.insert(0, str(Path(__file__).parents[1]))
import pdf_text
from summarize import is_supported, key_sentences

PAGES = [
    ["Fetal RHD genotyping in early pregnancy", "We tested 1,204 pregnant women at three hos-", "pitals between 2020 and 2024."],
    ["Results", "The overall sensi-", "tivity was 99.5% (95% CI 98.1-", "99.9) and the specificity", "was 98.2%."],
    ["Discussion", "The test worked well in this group of women.", "References", "1. Other A. Sensitivity was 12% in 77 women."],
]


def make_pdf(pages, title=""):
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.setTitle(title)
    for number, lines in enumerate(pages, 1):
        for i, line in enumerate(["Journal of Tests 2026", *lines, str(number)]):
            pdf.drawString(60, 780 - 20 * i, line)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def test_wrapped_lines_become_whole_sentences():
    title, text = pdf_text.read_pdf(make_pdf(PAGES, "Fetal RHD genotyping in early pregnancy"))
    assert title == "Fetal RHD genotyping in early pregnancy"
    assert "We tested 1,204 pregnant women at three hospitals between 2020 and 2024." in text
    assert "sensitivity was 99.5% (95% CI 98.1-99.9) and the specificity was 98.2%." in text
    assert "Journal of Tests" not in text and "12%" not in text  # header and references are gone
    assert "98.2%" in key_sentences(text)["Specificity"][0]
    assert is_supported("99.5% 98.1-99.9", "sensitivity was 99.5% (95% CI 98.1-99.9)", text)


def test_unhelpful_titles_are_ignored():
    assert pdf_text.read_pdf(make_pdf(PAGES, "Microsoft Word - final draft v2.docx"))[0] == ""


@pytest.mark.parametrize("data,words", [
    (b"not a pdf", "could not be read"), (make_pdf([["Scan"]]), "probably a scan")])
def test_bad_files_are_explained(data, words):
    with pytest.raises(pdf_text.PDFError, match=words):
        pdf_text.read_pdf(data)


def test_locked_file():
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(make_pdf(PAGES))))
    writer.encrypt("secret", algorithm="RC4-128")
    buffer = io.BytesIO()
    writer.write(buffer)
    with pytest.raises(pdf_text.PDFError, match="password"):
        pdf_text.read_pdf(buffer.getvalue())
