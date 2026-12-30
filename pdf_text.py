"""Get clean, readable text out of a PDF."""
import io
import re
from collections import Counter

from pypdf import PdfReader

MAX_PAGES = 200


class PDFError(ValueError):
    """A problem worth showing to the person using the app."""


def read_pdf(data: bytes) -> tuple[str, str]:
    """Return (title from the file's properties or "", cleaned text)."""
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise PDFError("This PDF is locked with a password.")
        if len(reader.pages) > MAX_PAGES:
            raise PDFError(f"This PDF has more than {MAX_PAGES} pages. Please upload a single paper.")
        pages = [page.extract_text() or "" for page in reader.pages]
        title = str((reader.metadata or {}).get("/Title") or "").strip()
    except PDFError:
        raise
    except Exception as exc:  # pypdf raises many different types on damaged files
        raise PDFError("This PDF could not be read. It may be damaged or locked.") from exc
    text = clean_pages(pages)
    if len(text) < 200:
        raise PDFError("No readable text found. This PDF is probably a scan.")
    return (title if _looks_like_a_title(title) else ""), text


def _looks_like_a_title(title: str) -> bool:
    return " " in title and len(title) >= 20 and not re.search(
        r"microsoft word|untitled|\.(docx?|pdf|tex|indd|qxd)\b", title, re.IGNORECASE)


def clean_pages(pages: list[str]) -> str:
    """Join lines back into sentences and drop page numbers, running headers and references."""
    split = [[" ".join(line.split()) for line in page.splitlines()] for page in pages]
    # The same line on most pages is a running header or footer. Digits are ignored so
    # "Page 3 of 9" and "Page 4 of 9" count as the same line.
    seen = Counter(key for page in split for key in {_shape(line) for line in page if line})
    repeated = {key for key, count in seen.items() if count >= 3 and count > len(pages) / 2}
    lines = [line for page in split for line in page
             if not re.fullmatch(r"\d{1,4}", line) and _shape(line) not in repeated]
    text = "\n".join(_without_references(lines))
    text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)   # "sensi-\ntivity" -> "sensitivity"
    text = re.sub(r"(?<=\d)-\n(?=\d)", "-", text)        # "98.1-\n99.9" -> "98.1-99.9"
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)         # a single line break is just wrapping
    return re.sub(r"\n{2,}", "\n\n", text).strip()


def _shape(line: str) -> str:
    return re.sub(r"\d+", "#", line).casefold()


def _without_references(lines: list[str]) -> list[str]:
    """Cut the reference list, whose numbers belong to other papers."""
    for i in range(len(lines) - 1, len(lines) // 3, -1):
        if re.fullmatch(r"(\d+\.?\s*)?(references|bibliography|literature cited)\s*:?", lines[i], re.IGNORECASE):
            return lines[:i]
    return lines
