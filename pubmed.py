"""Search PubMed through NCBI's public E-utilities API."""
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import requests

BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
MONTHS = {m: i for i, m in enumerate(
    "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


class PubMedError(RuntimeError):
    """A problem worth showing to the person using the app."""


@dataclass
class Paper:
    pmid: str
    title: str
    authors: list[str]
    journal: str
    date: str
    abstract: str

    @property
    def url(self) -> str:
        return f"https://pubmed.ncbi.nlm.nih.gov/{self.pmid}/"

    @property
    def author_line(self) -> str:
        extra = " et al." if len(self.authors) > 3 else ""
        return ", ".join(self.authors[:3]) + extra or "Authors not listed"


def build_query(terms: list[str]) -> str:
    """Join terms with OR. Plain terms match title/abstract; PubMed syntax is kept."""
    parts = []
    for term in (t.strip() for t in terms):
        if not term:
            continue
        advanced = re.search(r'["\[\]()]|\b(AND|OR|NOT)\b', term)
        parts.append(f"({term})" if advanced else f'"{term}"[Title/Abstract]')
    return " OR ".join(parts)


def _get(endpoint: str, params: dict) -> requests.Response:
    for wait in (1, 3, None):  # PubMed allows three requests a second, so a busy reply is worth a retry
        try:
            response = requests.post(f"{BASE}/{endpoint}", timeout=30,
                                     data={"db": "pubmed", "tool": "paper_finder", **params})
            if wait and (response.status_code == 429 or response.status_code >= 500):
                time.sleep(wait)
                continue
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            raise PubMedError("PubMed could not be reached. Please try again shortly.") from exc
    raise AssertionError("unreachable")


def search(terms: list[str], days: int, limit: int) -> tuple[list[Paper], int]:
    """Return (recent matching papers, newest first, total number of matches)."""
    query = build_query(terms)
    if not query:
        return [], 0
    try:
        result = _get("esearch.fcgi", {
            "term": query, "datetype": "pdat", "reldate": days,
            "retmax": limit, "sort": "pub_date", "retmode": "json",
        }).json()["esearchresult"]
    except (ValueError, KeyError) as exc:
        raise PubMedError("PubMed sent an unexpected reply. Please try again.") from exc
    if "ERROR" in result:
        raise PubMedError(f"PubMed rejected the search: {result['ERROR']}")
    ids = result.get("idlist", [])
    if not ids:
        return [], 0
    papers = parse_papers(_get("efetch.fcgi", {"id": ",".join(ids), "retmode": "xml"}).content)
    papers.sort(key=lambda p: p.date if p.date[:1].isdigit() else "", reverse=True)
    return papers, int(result["count"])


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split()) if node is not None else ""


def _date(article) -> str:
    """Prefer the online publication date, then the journal issue date."""
    for path in (".//Article/ArticleDate", ".//JournalIssue/PubDate"):
        node = article.find(path)
        if node is None:
            continue
        year, month, day = (node.findtext(k) or "" for k in ("Year", "Month", "Day"))
        if not year:
            return node.findtext("MedlineDate") or "Date not listed"
        number = MONTHS.get(month[:3].title()) or (int(month) if month.isdigit() else None)
        if number is None:
            return year
        return f"{year}-{number:02d}" + (f"-{int(day):02d}" if day.isdigit() else "")
    return "Date not listed"


def parse_papers(xml: bytes) -> list[Paper]:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise PubMedError("PubMed sent an unreadable reply. Please try again.") from exc
    papers = []
    for item in root.findall("PubmedArticle"):
        sections = []
        for node in item.findall(".//Article/Abstract/AbstractText"):
            label, body = node.get("Label"), _text(node)
            if body:
                sections.append(f"{label}: {body}" if label else body)
        authors = [
            " ".join(filter(None, (a.findtext("LastName"), a.findtext("Initials"))))
            or a.findtext("CollectiveName") or ""
            for a in item.findall(".//Article/AuthorList/Author")
        ]
        papers.append(Paper(
            pmid=item.findtext("MedlineCitation/PMID") or "",
            title=_text(item.find(".//ArticleTitle")) or "Untitled",
            authors=[a for a in authors if a],
            journal=item.findtext(".//Journal/ISOAbbreviation") or item.findtext(".//Journal/Title") or "",
            date=_date(item),
            abstract="\n\n".join(sections),
        ))
    return papers
