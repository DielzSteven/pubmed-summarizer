"""Export results to CSV and Markdown."""
import csv
import io

from summarize import is_supported, once_each

FIELDS = ["Title", "Date", "Journal", "Link", "Method", "Section", "Finding", "Source quote", "Check"]


def rows(result: dict) -> list[dict]:
    """One row per finding, so nothing is squeezed into a single cell."""
    base = {k: result[k.lower()] for k in ("Title", "Date", "Journal", "Link", "Method")}

    def row(section, finding, quote="", check=""):
        return {**base, "Section": section, "Finding": finding, "Source quote": quote, "Check": check}

    if result["sentences"] is not None:
        return [row(topic, s, s, "Copied from paper")
                for topic, s in once_each(result["sentences"])] or [
                    row("No key figures found", "")]

    s, source = result["summary"], result["text"]

    def check(claim, quote):
        return "Found in paper" if is_supported(claim, quote, source) else "Check manually"

    out = [row("Study design", s.study_design or "Not reported"),
           row("Sample size", s.sample_size or "Not reported", s.sample_size_quote or "",
               check(s.sample_size, s.sample_size_quote) if s.sample_size else ""),
           row("Population", s.population),
           row("Follow-up / attrition", s.follow_up_or_attrition or "Not reported")]
    for m in s.metrics:
        claim = m.value + (f" (CI {m.confidence_interval})" if m.confidence_interval else "")
        label = m.name + (f" - {m.condition}" if m.condition else "")
        out.append(row(label, claim, m.source_quote,
                       check(f"{m.value} {m.confidence_interval or ''}", m.source_quote)))
    out += [row("Caveat", c) for c in s.caveats] + [row("Takeaway", t) for t in s.takeaways]
    return out


def to_csv(results: list[dict]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, FIELDS)
    writer.writeheader()
    for result in results:
        writer.writerows(rows(result))
    return buffer.getvalue().encode("utf-8-sig")  # the BOM makes Excel read accents correctly


def to_markdown(results: list[dict]) -> str:
    lines = ["# Paper summaries", ""]
    for result in results:
        lines += [f"## {result['title']}", "",
                  " | ".join(filter(None, (result["journal"], result["date"], result["link"]))),
                  "", f"*Method: {result['method']}*", ""]
        for r in rows(result):
            note = f" _[{r['Check']}]_" if r["Check"] == "Check manually" else ""
            lines.append(f"- **{r['Section']}:** {r['Finding']}{note}")
        lines.append("")
    return "\n".join(lines)
