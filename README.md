# Paper Finder

[![Tests](https://github.com/DielzSteven/pubmed-summarizer/actions/workflows/tests.yml/badge.svg)](https://github.com/DielzSteven/pubmed-summarizer/actions/workflows/tests.yml)

Search PubMed for recent papers, summarize the ones you pick, and export the results.

Try it: https://pubmed-paper-finder.streamlit.app

The **Example summary** tab shows a finished summary of a real paper, so you can see one without an API key.

## What it does

Type your search terms and a date range (30 to 365 days). You get each paper's title, authors, journal, date and PubMed link. Tick the papers you want, or upload one as a PDF, then choose how to summarize them.

"Key sentences" is free and uses no AI. It shows the paper's own sentences that contain sample sizes and accuracy figures.

"AI summary" needs a key from Google Gemini, Anthropic, OpenAI or Groq, and fills in:

- study design, sample size, follow-up and attrition
- whether the group was selected or unselected
- sensitivity, specificity, PPV and NPV for each condition, with confidence intervals
- one or two caveats about sample size or bias
- three plain-language takeaways for clinicians

Everything exports to CSV (opens in Excel) or Markdown.

## How figures are checked

The AI has to copy the sentence each figure came from. The app then looks for that sentence in the paper and checks that the figure is in it. If either is missing, the figure is marked "Check manually". Caveats and takeaways get the same mark if they contain a number the paper never gives.

"Quote matches paper" means the words and numbers are there. It can't tell you the figure was understood correctly, so read the quote before you rely on it. This is a reading aid, not medical advice.

## Set up on your computer

You need Python 3.11 or newer. In a terminal opened in this folder:

    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt
    streamlit run app.py --server.headless false

On Mac or Linux, the second line is `source .venv/bin/activate`. If your browser doesn't open by itself, go to http://localhost:8501.

## Put it online

1. Copy this folder to a GitHub repository of your own.
2. Go to https://share.streamlit.io, create an app from that repository and choose `app.py`.

You can let visitors try a few AI summaries without their own key. Copy `.streamlit/secrets.toml.example` into the app's Settings > Secrets and fill in your key. Each visit gets 3 tries, with 40 a day across everyone, and only abstracts are allowed. You pay for whatever they use.

## Good to know

- An API key typed into the app is used for that visit and isn't saved. It goes only to the provider you chose.
- PubMed gives abstracts, not full papers. Upload the PDF to cover the full text.
- Scanned PDFs have no text to read, so they won't work.
- The reference list is left out, because its numbers belong to other papers.
- Google Gemini has a free plan, and you can get a key at https://aistudio.google.com/apikey. On that plan Google may use what you send, so don't upload unpublished papers.
- Groq's free plan has a small per-minute limit. Abstracts fit, most full papers don't.

## Files

| File | What's in it |
|---|---|
| `app.py` | the screen |
| `pubmed.py` | the PubMed search |
| `pdf_text.py` | reading PDFs |
| `summarize.py` | the AI instructions (`PROMPT`), the summary layout and the figure check |
| `providers.py` | one small function for each AI provider |
| `export.py` | the CSV and Markdown files |
| `example.json` | the saved example, from a paper by Li et al. (2022) used under CC BY |
| `tests/` | automatic checks: `pip install -r requirements-dev.txt`, then `python -m pytest` |
