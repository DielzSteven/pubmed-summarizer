# Paper Finder

Search PubMed for recent papers, pull out the key figures, and export them to a spreadsheet or a document.

## What it does
- Finds papers from the last 30, 90, 180 or 365 days using your own search terms.
- Lists title, authors, journal, date and a link to PubMed.
- Summarizes the papers you tick, in one of two ways:
  - **Key sentences (no AI):** free. Shows the paper's own sentences that contain sample sizes and accuracy figures.
  - **AI summary:** a full structured summary. Needs an Anthropic API key, which the provider bills for.
- Exports to CSV (opens in Excel) or Markdown.

## Set up (once)
You need Python 3.11 or newer. In a terminal opened in this folder:

    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt

On Mac or Linux, the second line is `source .venv/bin/activate`.

## Start it

    streamlit run app.py --server.headless false

Your browser opens the app. If it does not, go to http://localhost:8501.

## Use it
1. Edit the search terms on the left, one per line, and select **Find papers**.
2. Tick the papers you want and select **Summarize**.
3. Select **Download CSV** or **Download Markdown**.

To read a paper from your computer, use the **Upload a PDF** tab.

## Put it online
Upload this folder to a GitHub repository, then create an app at https://share.streamlit.io and choose `app.py`.

## Good to know
- **Status:** PubMed search, key sentences and export are tested. AI summaries and PDF upload are written but not yet tested.
- Your API key is used for the current session only and is never saved.
- PubMed supplies abstracts, not full papers. Upload the PDF to cover the full text.
- In AI summaries, each figure is compared with the paper's text. "Check manually" means the quote or number was not found there.
- "Found in paper" confirms the words and numbers are there. It does not prove the figure was interpreted correctly.
- This is a reading aid, not medical advice.

## Files
- `app.py`: the screen
- `pubmed.py`: the PubMed search
- `summarize.py`: the summaries, the AI instructions (`PROMPT`) and the figure check
- `export.py`: the CSV and Markdown files
- `tests/`: automatic checks (`pip install pytest`, then `python -m pytest`)
