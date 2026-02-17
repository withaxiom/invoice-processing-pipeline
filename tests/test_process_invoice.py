import os
import sys
import tempfile
import json
# Ensure project root is on sys.path so tests can import the module when the
# workspace path contains spaces.
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from process_invoice import fallback_simple_parse, validate_invoice, write_outputs


def test_fallback_simple_parse_reads_invoice_number_and_total():
    txt_path = os.path.join('samples', 'consulting_firm_invoice.txt')
    with open(txt_path, 'r') as f:
        txt = f.read()
    parsed = fallback_simple_parse(txt)
    assert parsed.get('invoice_number') is not None
    assert parsed.get('total') is not None


def test_validate_invoice_math_ok():
    data = {
        'vendor_name': 'X Corp',
        'invoice_number': '123',
        'invoice_date': '2026-02-01',
        'due_date': '2026-02-15',
        'line_items': [
            {'description': 'Item A', 'quantity': 2, 'unit_price': '10.00', 'total': '20.00'},
            {'description': 'Item B', 'quantity': 1, 'unit_price': '5.00', 'total': '5.00'},
        ],
        'subtotal': '25.00',
        'tax': '0.00',
        'total': '25.00',
        'currency': 'USD'
    }
    validated, flags = validate_invoice(data)
    # No critical flags expected for correct math
    assert not any('does not match' in f for f in flags)


def test_write_outputs_creates_files(tmp_path):
    data = {
        'vendor_name': 'Test',
        'vendor_address': 'Addr',
        'invoice_number': 'A1',
        'invoice_date': '2026-01-01',
        'due_date': '2026-01-31',
        'payment_terms': 'Net 30',
        'line_items': [{'description': 'Svc', 'quantity': 1, 'unit_price': 100, 'total': 100}],
        'subtotal': 100,
        'tax': 0,
        'total': 100,
        'currency': 'USD'
    }
    flags = []
    base = os.path.join(str(tmp_path), 'out_test')
    json_path, summary_path, items_path = write_outputs(data, flags, base)
    assert os.path.exists(json_path)
    assert os.path.exists(summary_path)
    assert os.path.exists(items_path)
    # quick JSON sanity
    with open(json_path, 'r') as f:
        obj = json.load(f)
    assert 'invoice' in obj
