"""Paper Finder: search PubMed, pull out the key figures, export them."""
import json
import threading
from datetime import date
from pathlib import Path

import streamlit as st

import export
import pdf_text
import pubmed
import summarize
from providers import PROVIDERS, SummaryError

PRESETS = ["noninvasive prenatal testing", "single-gene cfDNA", "fetal RhD"]
MAX_SELECTED = 10
DEMO_PER_VISIT, DEMO_PER_DAY = 3, 40
DEMO_MAX_CHARS = 8_000  # an abstract fits, a full paper does not

st.set_page_config(page_title="Paper Finder", page_icon=":material/biotech:", layout="wide")
state = st.session_state
state.setdefault("papers", None)
state.setdefault("total", 0)
state.setdefault("results", [])
state.setdefault("demo_used", 0)
first_visit = not state.get("visited")
state.visited = True


@st.cache_data(ttl=900, show_spinner=False)
def cached_search(terms: tuple[str, ...], days: int, limit: int):
    return pubmed.search(list(terms), days, limit)


@st.cache_data(show_spinner=False)
def read_example() -> dict:
    return json.loads(Path(__file__).with_name("example.json").read_text(encoding="utf-8"))


def example_result() -> dict:
    saved = read_example()
    return {**saved, "sentences": None, "summary": summarize.Summary.model_validate(saved["summary"])}


# ---- Optional: the owner can add a key in the app's secrets so visitors can try AI summaries ----
class DemoCounter:
    """Counts today's demo summaries across all visitors."""

    def __init__(self):
        self.lock, self.day, self.used = threading.Lock(), None, 0

    def take(self) -> bool:
        with self.lock:
            if self.day != date.today():
                self.day, self.used = date.today(), 0
            if self.used >= DEMO_PER_DAY:
                return False
            self.used += 1
            return True


@st.cache_resource
def demo_counter() -> DemoCounter:
    return DemoCounter()


def demo_access() -> tuple[str, str, str] | None:
    """(provider, key, model) from the app's secrets, or None when no demo key is set."""
    try:
        demo = st.secrets["demo"]
        provider, key = demo["provider"], demo["api_key"]
        return (provider, key, demo.get("model", PROVIDERS[provider].default_model)) if key else None
    except (KeyError, FileNotFoundError):  # no secrets file, or no [demo] part in it
        return None


def analyse(items: list[dict], ai: tuple[str, str, str] | None, on_demo: bool) -> None:
    """items: dicts with title, authors, date, journal, link and text."""
    results, bar = [], st.progress(0.0, f"Reading 1 of {len(items)}...")
    for i, item in enumerate(items, 1):
        bar.progress((i - 1) / len(items), f"Reading {i} of {len(items)}...")
        try:
            if not ai:
                results.append({**item, "summary": None, "method": "Key sentences (no AI)",
                                "sentences": summarize.key_sentences(item["text"])})
                continue
            if on_demo:
                if len(item["text"]) > DEMO_MAX_CHARS:
                    raise SummaryError("Free tries cover abstracts only. Add your own API key for full papers.")
                if state.demo_used >= DEMO_PER_VISIT:
                    raise SummaryError("You have used your free tries. Add your own API key to continue.")
                if not demo_counter().take():
                    raise SummaryError("Today's free tries are used up. Add your own API key, or come back tomorrow.")
                state.demo_used += 1
            provider, key, model = ai
            results.append({**item, "sentences": None, "method": f"AI summary ({model})",
                            "summary": summarize.summarize_with_ai(item["text"], provider, key, model)})
        except SummaryError as exc:
            st.error(f"{item['title']}: {exc}")
    bar.empty()
    state.results = results


def show_result(result: dict) -> None:
    with st.container(border=True):
        st.markdown("#### " + result["title"].replace("$", r"\$"))
        st.caption(" · ".join(filter(None, (result["authors"], result["journal"], result["date"], result["method"]))))
        if result["link"]:
            st.link_button("Open in PubMed", result["link"])
        if result["sentences"] is not None:
            if not result["sentences"]:
                st.info("No sample size or accuracy figures found in this text.")
            for topics, sentence in summarize.once_each(result["sentences"]):
                st.markdown(f"**{topics}**")
                st.text(sentence)
            return

        found = export.rows(result)
        facts = [r for r in found if r["Section"] in ("Study design", "Sample size", "Population", "Follow-up / attrition")]
        for col, r in zip(st.columns(4), facts):
            col.markdown(f"**{r['Section']}**")
            col.text(r["Finding"])
            if r["Check"]:
                col.caption(r["Check"])

        st.markdown("**Accuracy figures**")
        metrics = [r for r in found if r["Section"] in ("Sensitivity", "Specificity", "PPV", "NPV")]
        if metrics:
            st.dataframe(
                [{"Measure": r["Section"], "Condition": r["Condition"], "Value": r["Finding"],
                  "95% CI": r["95% CI"] or "Not reported", "Check": r["Check"], "Source quote": r["Source quote"]}
                 for r in metrics],
                hide_index=True, width="stretch", height=35 * (len(metrics) + 1) + 3,  # tall enough for every row
                column_config={"Source quote": st.column_config.TextColumn(width="large")})
        else:
            st.text("The paper gives no sensitivity, specificity, PPV or NPV.")

        for col, label, section in zip(st.columns(2), ("Caveats", "Takeaways for clinicians"), ("Caveat", "Takeaway")):
            col.markdown(f"**{label}**")
            for r in found:
                if r["Section"] == section:
                    col.text("• " + r["Finding"] + (f" [{r['Check']}]" if r["Check"] else ""))

        with st.expander("Quotes behind the study details"):
            for r in facts:
                if r["Source quote"]:
                    st.markdown(f"**{r['Section']}**")
                    st.text(r["Source quote"])


def show_downloads(results: list[dict], name: str) -> None:
    with st.container(horizontal=True):
        st.download_button("Download CSV", export.to_csv(results), f"{name}.csv", "text/csv", key=f"csv_{name}")
        st.download_button("Download Markdown", export.to_markdown(results), f"{name}.md", "text/markdown",
                           key=f"md_{name}")


with st.sidebar:
    st.header("Search")
    terms = st.text_area("Search terms, one per line", "\n".join(PRESETS), height=130,
                         help="A paper matches if any line matches. PubMed syntax such as AND also works.")
    days = st.selectbox("Published in the last", [30, 90, 180, 365], index=1, format_func=lambda d: f"{d} days")
    limit = st.slider("Papers to show", 5, 50, 20, step=5)
    find = st.button("Find papers", type="primary", width="stretch")
    st.divider()
    st.header("Summaries")
    demo = demo_access()
    use_ai = st.radio("Method", ["Key sentences (no AI)", "AI summary"], index=1 if demo else 0,
                      captions=["Free. Shows the paper's own sentences.",
                                f"Full summary. {DEMO_PER_VISIT} free tries, or use your own key." if demo
                                else "Full summary. Uses your API key."]) == "AI summary"
    ai, on_demo = None, False
    if use_ai:
        provider = st.selectbox("AI provider", list(PROVIDERS))
        if PROVIDERS[provider].note:
            st.caption(PROVIDERS[provider].note)
        key = st.text_input(f"{provider} API key", type="password", key=f"key_{provider}",
                            help="Used for this visit only. Not saved.").strip()
        model = st.text_input("Model", PROVIDERS[provider].default_model, key=f"model_{provider}").strip()
        if key and model:
            ai = (provider, key, model)
        elif demo:
            ai, on_demo = demo, True
            st.caption(f"Free tries left: {max(DEMO_PER_VISIT - state.demo_used, 0)}. These use {demo[2]} on {demo[0]}.")
        else:
            st.caption(f"[Get a key from {provider}]({PROVIDERS[provider].key_page})")

st.title("Paper Finder")
st.write("Find recent PubMed papers, pull out the key figures, and export them.")
ready = not use_ai or ai is not None
if not ready:
    st.warning("Enter an API key in the sidebar to use AI summaries.")

search_tab, pdf_tab, example_tab = st.tabs(["Search PubMed", "Upload a PDF", "Example summary"])

with search_tab:
    if find or first_visit:  # the first visit shows the preset search straight away
        if find:
            state.results = []
        try:
            with st.spinner("Searching PubMed..."):
                state.papers, state.total = cached_search(tuple(terms.splitlines()), days, limit)
        except pubmed.PubMedError as exc:
            state.papers = None
            st.error(str(exc))
    if state.papers is None:
        st.info("Choose your search terms in the sidebar, then select **Find papers**.")
    elif not state.papers:
        st.info("No papers found. Try a longer date range or different terms.")
    else:
        st.write(f"Showing {len(state.papers)} of {state.total} matching papers. "
                 f"Tick up to {MAX_SELECTED} to summarize.")
        table = st.dataframe(
            [{"Date": p.date, "Title": p.title, "Authors": p.author_line, "Journal": p.journal,
              "Abstract": "Yes" if p.abstract else "No", "Link": p.url} for p in state.papers],
            hide_index=True, width="stretch", on_select="rerun", selection_mode="multi-row",
            key="paper_table_" + "_".join(p.pmid for p in state.papers[:3]) + f"_{len(state.papers)}",
            column_config={"Title": st.column_config.TextColumn(width="large"),
                           "Link": st.column_config.LinkColumn(display_text="Open")},
        )
        chosen = [state.papers[i] for i in table.selection.rows if i < len(state.papers)]
        usable = [p for p in chosen if p.abstract]
        if not state.results and not chosen:
            st.caption("Want to see a finished one first? Open the **Example summary** tab above.")
        if len(usable) < len(chosen):
            st.warning(f"{len(chosen) - len(usable)} selected without an abstract will be skipped.")
        if len(usable) > MAX_SELECTED:
            st.warning(f"Please select {MAX_SELECTED} papers or fewer.")
        if st.button(f"Summarize {len(usable)} selected" if usable else "Summarize selected", type="primary",
                     disabled=not usable or len(usable) > MAX_SELECTED or not ready):
            analyse([{"title": p.title, "authors": p.author_line, "date": p.date, "journal": p.journal,
                      "link": p.url, "text": p.abstract} for p in usable], ai, on_demo)

with pdf_tab:
    st.write("PubMed only has abstracts. Upload the paper itself to cover the full text.")
    upload = st.file_uploader("Paper as a PDF", type="pdf")
    if st.button("Summarize PDF", type="primary", disabled=upload is None or not ready):
        try:
            title, text = pdf_text.read_pdf(upload.getvalue())
            analyse([{"title": title or upload.name, "authors": "", "date": "", "journal": "", "link": "",
                      "text": text}], ai, on_demo)
        except pdf_text.PDFError as exc:
            st.error(str(exc))

with example_tab:
    example = example_result()
    st.write("This is what an AI summary looks like. It was made earlier from a real paper and saved with the app, "
             "so you can see one without an API key.")
    show_downloads([example], "example")
    show_result(example)
    st.caption(example["license"])

if state.results:
    st.divider()
    st.subheader("Summaries")
    show_downloads(state.results, "summaries")
    for item in state.results:
        show_result(item)
    st.caption("A reading aid, not medical advice. Check figures against the paper before relying on them.")
