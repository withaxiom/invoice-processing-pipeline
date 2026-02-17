#!/usr/bin/env python3
"""
process_invoice.py

Invoice Processing Pipeline demo script.

Features:
- Accepts a PDF invoice file as input
- Extracts text from PDF (with OCR fallback for scanned PDFs)
- Sends extracted text to an LLM (Anthropic Claude or local Ollama) to parse structured invoice data
- Validates extracted fields and math
- Flags exceptions (missing fields, mismatched totals, unusual amounts)
- Outputs structured data as JSON and CSV

Usage:
  python process_invoice.py invoice.pdf --output results

Set environment variables to configure LLM:
- LLM_PROVIDER: 'claude' or 'ollama' (default: 'ollama')
- CLAUDE_API_KEY: required if LLM_PROVIDER=claude

This script is intended as a demo — adapt prompts and validation rules for production use.
"""

import argparse
import os
import json
import requests
import fitz  # PyMuPDF
from pdf2image import convert_from_path
import pytesseract
from PIL import Image
from dateutil import parser as dateparser
import jsonschema
from jsonschema import Draft7Validator
import csv
from decimal import Decimal, InvalidOperation
import re


def extract_text_from_pdf(path):
    """Extract text from a PDF file. If the PDF yields little or no text, fall back to OCR.

    Returns the concatenated text from all pages.
    Raises an exception on unreadable/corrupted PDFs.
    """
    try:
        doc = fitz.open(path)
    except Exception as e:
        raise RuntimeError(f"Failed to open PDF: {e}")

    text_pages = []
    for page in doc:
        try:
            text = page.get_text()
        except Exception:
            text = ""
        text_pages.append(text or "")

    full_text = "\n".join(text_pages).strip()

    # If there's very little extracted text, try OCR (useful for scanned PDFs)
    if len(full_text) < 100:
        try:
            images = convert_from_path(path)
            ocr_texts = []
            for img in images:
                ocr_texts.append(pytesseract.image_to_string(img))
            full_text = "\n".join(ocr_texts).strip()
        except Exception as e:
            raise RuntimeError(f"Failed OCR pass on PDF: {e}")

    if not full_text:
        raise RuntimeError("No text could be extracted from the PDF (corrupted or empty).")

    return full_text


def call_llm(prompt, provider="ollama", timeout=60):
    """Call an LLM to extract structured invoice data from text.

    Supports 'ollama' (local) and 'claude' (Anthropic) providers. Returns raw text response.
    """
    provider = provider.lower()
    if provider == "ollama":
        url = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
        model = os.environ.get("OLLAMA_MODEL", "qwen-3")
        body = {"model": model, "prompt": prompt, "max_tokens": 1500}
        try:
            r = requests.post(url, json=body, timeout=timeout)
            r.raise_for_status()
            return r.text
        except Exception as e:
            raise RuntimeError(f"Ollama request failed: {e}")

    elif provider == "claude":
        api_key = os.environ.get("CLAUDE_API_KEY")
        if not api_key:
            raise RuntimeError("CLAUDE_API_KEY not set in environment")
        url = "https://api.anthropic.com/v1/complete"
        headers = {"x-api-key": api_key, "Content-Type": "application/json"}
        body = {
            "model": os.environ.get("CLAUDE_MODEL", "claude-2"),
            "prompt": prompt,
            "max_tokens": 800,
            "temperature": 0,
        }
        try:
            r = requests.post(url, headers=headers, json=body, timeout=timeout)
            r.raise_for_status()
            return r.text
        except Exception as e:
            raise RuntimeError(f"Claude request failed: {e}")

    else:
        raise ValueError(f"Unsupported LLM provider: {provider}")


def extract_json_from_llm_response(text):
    """Try to find the first JSON object in the LLM response text and parse it."""
    start = text.find("{")
    if start == -1:
        raise ValueError("No JSON object found in LLM response")
    stack = []
    for i in range(start, len(text)):
        ch = text[i]
        if ch == "{":
            stack.append(i)
        elif ch == "}":
            stack.pop()
            if not stack:
                candidate = text[start : i + 1]
                try:
                    return json.loads(candidate)
                except Exception:
                    pass
    raise ValueError("Unable to parse JSON from LLM response")


def build_invoice_prompt(invoice_text):
    """Return a prompt asking the LLM to extract invoice fields in strict JSON format."""
    schema = {
        "vendor_name": "string",
        "vendor_address": "string",
        "invoice_number": "string",
        "invoice_date": "YYYY-MM-DD or human-friendly date string",
        "due_date": "YYYY-MM-DD or human-friendly date string",
        "payment_terms": "string",
        "line_items": [
            {"description": "string", "quantity": "number", "unit_price": "number", "total": "number"}
        ],
        "subtotal": "number",
        "tax": "number",
        "total": "number",
        "currency": "string (e.g., USD)"
    }

    prompt = (
        "You are an invoice parsing assistant.\n"
        "Extract structured invoice data from the provided invoice text.\n"
        "Return a single valid JSON object and nothing else that matches this schema:\n"
        f"{json.dumps(schema, indent=2)}\n\n"
        "Invoice text:\n-----BEGIN INVOICE TEXT-----\n"
        + invoice_text
        + "\n-----END INVOICE TEXT-----\n\n"
        "Rules:\n"
        "- Dates: use ISO format YYYY-MM-DD where possible.\n"
        "- Numbers: provide numeric values (no currency symbols) for subtotal/tax/total and line item prices/totals.\n"
        "- Line items: include an array of items with description, quantity, unit_price, and total.\n"
        "- If a field cannot be found, set it to null.\n"
        "- Ensure JSON parses cleanly.\n"
    )
    return prompt


def safe_decimal(val):
    """Convert a value to Decimal safely. Accepts strings or numbers.

    Returns Decimal or raises InvalidOperation.
    """
    if val is None:
        raise InvalidOperation("None value")
    if isinstance(val, (int, float, Decimal)):
        return Decimal(str(val))
    s = str(val).strip()
    s = re.sub(r"[^0-9.\-]", "", s)
    return Decimal(s)


def validate_invoice(data):
    """Perform validation checks on parsed invoice data and return (validated_data, flags).

    Flags is a list of issue strings.
    """
    flags = []
    schema_errors = []
    required = [
        "vendor_name",
        "invoice_number",
        "invoice_date",
        "due_date",
        "line_items",
        "subtotal",
        "total",
    ]
    for f in required:
        if f not in data or data.get(f) in (None, ""):
            flags.append(f"Missing required field: {f}")

    
            # Schema validation (JSON Schema) to capture structural issues
    for d in ["invoice_date", "due_date"]:
        val = data.get(d)
        if val:
            try:
                parsed = dateparser.parse(val)
                data[d] = parsed.date().isoformat()
            except Exception:
                flags.append(f"Unrecognized date format for {d}: {val}")

    try:
        line_sum = Decimal('0')
        for li in data.get("line_items", []) or []:
            try:
                li_total = safe_decimal(li.get("total"))
            except Exception:
                try:
                    q = safe_decimal(li.get("quantity") or 0)
                    up = safe_decimal(li.get("unit_price") or 0)
                    li_total = q * up
                    li["total"] = float(li_total)
                except Exception:
                    flags.append(f"Unable to parse line item total: {li}")
                    li_total = Decimal('0')
            line_sum += li_total

        subtotal = safe_decimal(data.get("subtotal")) if data.get("subtotal") is not None else None
        tax = safe_decimal(data.get("tax")) if data.get("tax") not in (None, "") else Decimal('0')
        total = safe_decimal(data.get("total")) if data.get("total") is not None else None

        if subtotal is not None:
            if abs(line_sum - subtotal) > Decimal('0.5'):
                flags.append(f"Line items sum ({line_sum}) does not match subtotal ({subtotal})")
        if subtotal is not None and total is not None:
            if abs((subtotal + tax) - total) > Decimal('0.5'):
                flags.append(f"Subtotal + tax ({subtotal + tax}) does not match total ({total})")

        if total is not None and total > Decimal('100000'):
            flags.append(f"Unusually large invoice total: {total}")
    except InvalidOperation as e:
        flags.append(f"Numeric parsing error: {e}")

    return data, flags


def write_outputs(data, flags, output_base):
    """Write structured outputs: JSON and CSVs.

    Creates: output_base.json, output_base_summary.csv, output_base_line_items.csv
    """
    os.makedirs(os.path.dirname(output_base) or '.', exist_ok=True)
    json_path = f"{output_base}.json"
    with open(json_path, "w", encoding="utf-8") as f:
        out = {"invoice": data, "flags": flags}
        json.dump(out, f, indent=2, default=str)

    summary_path = f"{output_base}_summary.csv"
    summary_fields = [
        "vendor_name",
        "vendor_address",
        "invoice_number",
        "invoice_date",
        "due_date",
        "payment_terms",
        "subtotal",
        "tax",
        "total",
        "currency",
    ]
    with open(summary_path, "w", newline='', encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=summary_fields)
        writer.writeheader()
        row = {k: data.get(k) for k in summary_fields}
        writer.writerow(row)

    items_path = f"{output_base}_line_items.csv"
    item_fields = ["description", "quantity", "unit_price", "total"]
    with open(items_path, "w", newline='', encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=item_fields)
        writer.writeheader()
        for li in data.get("line_items", []) or []:
            writer.writerow({
                "description": li.get("description"),
                "quantity": li.get("quantity"),
                "unit_price": li.get("unit_price"),
                "total": li.get("total"),
            })

    return json_path, summary_path, items_path


def fallback_simple_parse(text):
    """A very small rule-based fallback extractor in case the LLM is unavailable."""
    data = {
        "vendor_name": None,
        "vendor_address": None,
        "invoice_number": None,
        "invoice_date": None,
        "due_date": None,
        "payment_terms": None,
        "line_items": [],
        "subtotal": None,
        "tax": None,
        "total": None,
        "currency": None,
    }
    m = re.search(r"Invoice\s*(?:No\.?|#)?\s*[:\-\s]*(\S+)", text, re.IGNORECASE)
    if m:
        data["invoice_number"] = m.group(1).strip()

    m = re.search(r"Date\s*[:\-\s]*(\S+\s+\d{1,2},?\s*\d{4}|\d{4}-\d{2}-\d{2})", text, re.IGNORECASE)
    if m:
        data["invoice_date"] = m.group(1).strip()

    m = re.search(r"Total\s*[:\-\s]*\$?([0-9,]+\.?[0-9]{0,2})", text, re.IGNORECASE)
    if m:
        data["total"] = m.group(1).replace(',', '')

    return data


def process_invoice_file(path, output_base, provider):
    invoice_text = extract_text_from_pdf(path)

    prompt = build_invoice_prompt(invoice_text)

    try:
        raw = call_llm(prompt, provider=provider)
        try:
            parsed = extract_json_from_llm_response(raw)
        except Exception:
            parsed = json.loads(raw)
    except Exception as e:
        print(f"LLM extraction failed: {e}\nFalling back to simple parser.")
        parsed = fallback_simple_parse(invoice_text)

    validated, flags = validate_invoice(parsed)

    json_path, summary_path, items_path = write_outputs(validated, flags, output_base)

    print("Wrote:")
    print(f"  {json_path}")
    print(f"  {summary_path}")
    print(f"  {items_path}")
    if flags:
        print("Flags:")
        for f in flags:
            print(f" - {f}")
    else:
        print("No validation flags.")


def main():
    parser = argparse.ArgumentParser(description="Process an invoice PDF and extract structured data.")
    parser.add_argument("input", help="Path to invoice PDF file")
    parser.add_argument("--output", help="Output base path (no extension). Example: results/invoice1", default="results")
    parser.add_argument("--provider", help="LLM provider: ollama or claude. Defaults to env LLM_PROVIDER or 'ollama'.")
    args = parser.parse_args()

    provider = args.provider or os.environ.get("LLM_PROVIDER", "ollama")

    if not os.path.exists(args.input):
        print(f"Input file not found: {args.input}")
        return

    try:
        process_invoice_file(args.input, args.output, provider)
    except Exception as e:
        print(f"Error processing invoice: {e}")


if __name__ == "__main__":
    main()
