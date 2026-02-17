Invoice Processing Pipeline (Demo)

This repository contains a demo Python script that extracts structured invoice data from PDF files, validates the results, flags exceptions, and writes JSON and CSV outputs. It's intended as a demo for prospects and internal demos at AXIOM Collective.

Files added:

- process_invoice.py: main CLI script that accepts a PDF and produces structured outputs.
- requirements.txt: Python package dependencies.
- samples/: three sample invoice text files for testing (law firm, consulting, medical office).

Quick start (macOS):

1. Install system dependencies:

   - poppler is required by pdf2image. Install via Homebrew: brew install poppler
   - tesseract is required for OCR fallback: brew install tesseract

2. Create a Python virtual environment and install Python dependencies:

   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt

3. Configure an LLM provider. Supported options:

   - Ollama (local) — recommended for demos: run a local Ollama server and set LLM_PROVIDER=ollama. The script expects the Ollama API at http://localhost:11434/api/generate by default and model name qwen-3.
   - Claude (Anthropic) — set LLM_PROVIDER=claude and set CLAUDE_API_KEY in your environment.

If you don't have an LLM available, the script will fall back to a simple rule-based parser (less accurate).

4. Run the demo against a sample invoice (text samples are provided; to test fully, create a simple PDF):

   python process_invoice.py samples/law_firm_invoice.txt --output results/law_firm --provider ollama

Outputs:

- results/*.json — full structured JSON with invoice and flags keys.
- results/*_summary.csv — one-row summary with main invoice fields.
- results/*_line_items.csv — all line items as CSV.

Behavior and features:

- Extracts text using PyMuPDF. If the PDF appears scanned (little text), it uses pdf2image + pytesseract OCR.
- Sends extracted text to the configured LLM and requests a strict JSON output. The script parses the JSON response.
- Validates required fields and arithmetic (line items sum, subtotal + tax == total) with tolerances and emits flags for exceptions.
- Provides clear errors for corrupted/unreadable PDFs and falls back to a simple parser when the LLM is unavailable.

Notes and next steps:

- The LLM prompt and validation logic are intentionally straightforward for demo purposes. For production, you should:
  - Harden prompt engineering and include few-shot examples.
  - Add schema validation (e.g., with jsonschema).
  - Add better date parsing and currency normalization.
  - Add unit tests and CI checks.

Deploying as a fullstack app on Netlify
-------------------------------------

This repo includes a lightweight static frontend in `web/` and a Netlify Function at `netlify/functions/parse-invoice.js`.

How it works:
- The browser extracts text from uploaded PDFs using PDF.js; if the PDF is scanned it falls back to Tesseract.js OCR.
- The extracted text is POSTed to the Netlify Function which calls your configured LLM (Ollama or Claude) to return a structured JSON invoice.
- The function performs basic validation and returns `invoice` + `flags` which are displayed to the user and downloadable as JSON/CSV.

Deploy steps (Netlify):

1. Commit your changes to git and push to a repo.
2. Create a new site on Netlify and connect the repo.
3. In Netlify site settings > Build & deploy > Environment, set any of the following as needed:
   - `LLM_PROVIDER` (defaults to `ollama`)
   - `OLLAMA_URL`, `OLLAMA_MODEL` if using Ollama
   - `CLAUDE_API_KEY`, `CLAUDE_MODEL` if using Anthropic Claude
4. Netlify auto-build will publish the `web/` folder and install the Netlify Function.

Local dev (preview):
- You can test locally by running the Netlify CLI (`npm i -g netlify-cli`) and `netlify dev` from the repo root; functions will be proxied locally.


Contact:

For help adapting this for a demo or production integration, ping the AXIOM Collective demo team.
