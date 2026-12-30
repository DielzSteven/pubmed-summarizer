"""Export results to CSV and Markdown."""
import csv
import io

from summarize import is_supported, numbers_in_source, once_each

FIELDS = ["Title", "Authors", "Date", "Journal", "Link", "Method",
          "Section", "Condition", "Finding", "95% CI", "Check", "Source quote"]
FOUND, MANUAL, COPIED = "Quote matches paper", "Check manually", "Copied from paper"


def rows(result: dict) -> list[dict]:
    """One row per finding, so nothing is squeezed into a single cell."""
    base = {k: result.get(k.lower(), "") for k in FIELDS[:6]}

    def row(section, finding, quote="", check="", condition="", interval=""):
        return {**base, "Section": section, "Condition": condition, "Finding": finding,
                "95% CI": interval, "Check": check, "Source quote": quote}

    if result["sentences"] is not None:
        return [row(topic, s, s, COPIED) for topic, s in once_each(result["sentences"])] or [
            row("No key figures found", "")]

    s, source = result["summary"], result["text"]

    def fact(section, item):
        if not item.value or item.value == "Not reported":
            return row(section, "Not reported")
        return row(section, item.value, item.source_quote or "",
                   FOUND if is_supported(item.value, item.source_quote, source) else MANUAL)

    def point(section, text):
        return row(section, text, check="" if numbers_in_source(text, source) else MANUAL)

    return [
        fact("Study design", s.study_design),
        fact("Sample size", s.sample_size),
        fact("Population", s.population),
        fact("Follow-up / attrition", s.follow_up_or_attrition),
        *(row(m.name, m.value, m.source_quote,
              FOUND if is_supported(f"{m.value} {m.confidence_interval or ''}", m.source_quote, source) else MANUAL,
              m.condition or "", m.confidence_interval or "") for m in s.metrics),
        *(point("Caveat", c) for c in s.caveats),
        *(point("Takeaway", t) for t in s.takeaways),
    ]


def _cell(value: str) -> str:
    # Excel runs a cell that starts with one of these as a formula. An apostrophe stops that.
    return "'" + value if value[:1] in ("=", "+", "@") else value


def to_csv(results: list[dict]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, FIELDS)
    writer.writeheader()
    for result in results:
        writer.writerows({k: _cell(v) for k, v in r.items()} for r in rows(result))
    return buffer.getvalue().encode("utf-8-sig")  # the BOM makes Excel read accents correctly


def to_markdown(results: list[dict]) -> str:
    lines = ["# Paper summaries", ""]
    for result in results:
        lines += [f"## {result['title']}", ""]
        about = [result.get("authors", ""), result["journal"], result["date"], result["link"]]
        if any(about):
            lines += [" | ".join(filter(None, about)), ""]
        lines += [f"*Method: {result['method']}*", ""]
        for r in rows(result):
            section = r["Section"] + (f" ({r['Condition']})" if r["Condition"] else "")
            interval = f" (95% CI {r['95% CI']})" if r["95% CI"] else ""
            note = " _[Check manually]_" if r["Check"] == MANUAL else ""
            lines.append(f"- **{section}:** {r['Finding']}{interval}{note}")
            if r["Check"] in (FOUND, MANUAL) and r["Source quote"]:
                lines.append(f"  > {r['Source quote']}")
        lines.append("")
    return "\n".join(lines)
