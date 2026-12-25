"""Paper Finder: search PubMed, pull out the key figures, export them."""
import io

import streamlit as st

import export
import pubmed
import summarize

PRESETS = ["noninvasive prenatal testing", "single-gene cfDNA", "fetal RhD"]
MAX_SELECTED = 10

st.set_page_config(page_title="Paper Finder", page_icon=":material/biotech:", layout="wide")
state = st.session_state
state.setdefault("papers", None)
state.setdefault("total", 0)
state.setdefault("results", [])


@st.cache_data(ttl=900, show_spinner=False)
def cached_search(terms: tuple[str, ...], days: int, limit: int):
    return pubmed.search(list(terms), days, limit)


def read_pdf(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ValueError("PDF reading needs one more package. Run: pip install -r requirements.txt")
    try:
        text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
    except Exception as exc:  # pypdf raises many different types on damaged files
        raise ValueError("This PDF could not be read. It may be damaged or locked.") from exc
    if len(text.strip()) < 200:
        raise ValueError("No readable text found. This PDF is probably a scan.")
    return text


def analyse(items: list[dict], use_ai: bool, key: str, model: str) -> None:
    """items: dicts with title, date, journal, link and text."""
    results, bar = [], st.progress(0.0, "Reading papers...")
    for i, item in enumerate(items, 1):
        try:
            if use_ai:
                extra = {"summary": summarize.summarize_with_ai(item["text"], key, model),
                         "sentences": None, "method": f"AI summary ({model})"}
            else:
                extra = {"summary": None, "sentences": summarize.key_sentences(item["text"]),
                         "method": "Key sentences (no AI)"}
            results.append({**item, **extra})
        except summarize.SummaryError as exc:
            st.error(f"{item['title']}: {exc}")
        bar.progress(i / len(items), f"Read {i} of {len(items)}")
    bar.empty()
    state.results = results


def show_result(result: dict) -> None:
    with st.container(border=True):
        st.markdown("#### " + result["title"].replace("$", r"\$"))
        st.caption(" · ".join(filter(None, (result["journal"], result["date"], result["method"]))))
        if result["link"]:
            st.link_button("Open in PubMed", result["link"])
        if result["sentences"] is not None:
            if not result["sentences"]:
                st.info("No sample size or accuracy figures found in this text.")
            for topics, sentence in summarize.once_each(result["sentences"]):
                st.markdown(f"**{topics}**")
                st.text(sentence)
            return
        summary = result["summary"]
        cols = st.columns(4)
        for col, label, value in zip(
            cols, ("Study design", "Sample size", "Population", "Follow-up / attrition"),
            (summary.study_design, summary.sample_size, summary.population, summary.follow_up_or_attrition),
        ):
            col.markdown(f"**{label}**")
            col.text(value or "Not reported")
        table = [{k: r[k] for k in ("Section", "Finding", "Check", "Source quote")}
                 for r in export.rows(result) if r["Check"]]
        if table:
            st.dataframe(table, hide_index=True, width="stretch")
        left, right = st.columns(2)
        for col, label, points in ((left, "Caveats", summary.caveats), (right, "Takeaways", summary.takeaways)):
            col.markdown(f"**{label}**")
            for point in points:
                col.text("• " + point)


with st.sidebar:
    st.header("Search")
    terms = st.text_area("Search terms, one per line", "\n".join(PRESETS), height=130,
                         help="A paper matches if any line matches. PubMed syntax such as AND also works.")
    days = st.selectbox("Published in the last", [30, 90, 180, 365], index=1, format_func=lambda d: f"{d} days")
    limit = st.slider("Papers to show", 5, 50, 20, step=5)
    find = st.button("Find papers", type="primary", width="stretch")
    st.divider()
    st.header("Summaries")
    mode = st.radio("Method", ["Key sentences (no AI)", "AI summary"],
                    captions=["Free. Shows the paper's own sentences.", "Full summary. Uses your API key."])
    use_ai = mode == "AI summary"
    key = model = ""
    if use_ai:
        key = st.text_input("Anthropic API key", type="password", help="Used for this session only. Not saved.")
        model = st.text_input("Model", summarize.DEFAULT_MODEL)

st.title("Paper Finder")
st.write("Find recent PubMed papers, pull out the key figures, and export them.")
ready = not use_ai or bool(key.strip() and model.strip())
if not ready:
    st.warning("Enter an API key and a model in the sidebar to use AI summaries.")

search_tab, pdf_tab = st.tabs(["Search PubMed", "Upload a PDF"])

with search_tab:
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
        if len(usable) < len(chosen):
            st.warning(f"{len(chosen) - len(usable)} selected without an abstract will be skipped.")
        if len(usable) > MAX_SELECTED:
            st.warning(f"Please select {MAX_SELECTED} papers or fewer.")
        if st.button(f"Summarize {len(usable)} selected", type="primary",
                     disabled=not usable or len(usable) > MAX_SELECTED or not ready):
            analyse([{"title": p.title, "date": p.date, "journal": p.journal, "link": p.url,
                      "text": p.abstract} for p in usable], use_ai, key.strip(), model.strip())

with pdf_tab:
    upload = st.file_uploader("Paper as a PDF", type="pdf")
    if st.button("Summarize PDF", type="primary", disabled=upload is None or not ready):
        try:
            analyse([{"title": upload.name, "date": "", "journal": "", "link": "",
                      "text": read_pdf(upload.getvalue())}], use_ai, key.strip(), model.strip())
        except ValueError as exc:
            st.error(str(exc))

if state.results:
    st.divider()
    st.subheader("Summaries")
    a, b, _ = st.columns([1, 1, 3])
    a.download_button("Download CSV", export.to_csv(state.results), "summaries.csv", "text/csv", width="stretch")
    b.download_button("Download Markdown", export.to_markdown(state.results), "summaries.md",
                      "text/markdown", width="stretch")
    for item in state.results:
        show_result(item)
    st.caption("A reading aid, not medical advice. Check figures against the paper before relying on them.")
