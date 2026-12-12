"""Fail the build if the engine gets worse. Run after `python -m tributary all`."""
import json
import sys
from pathlib import Path

b = Path(__file__).resolve().parent.parent / 'build'
s, summary = json.loads((b / 'score.json').read_text()), json.loads((b / 'out' / 'summary.json').read_text())
f, idn, labs = s['faults'], s['identity'], s['labs']
checks = {
    'every broken message is sent back': f['broken rejected'] == f['broken sent'],
    'every resend is recognised': f['duplicates caught'] == f['duplicates sent'],
    'no good message is sent back': f['clean rejected'] == 0,
    'no wrong merges': idn['wrong_merges'] == 0,
    'record-pair recall at least 99%': idn['recall'] >= 0.99,
    'every FHIR resource is valid': summary['fhir_invalid'] == 0,
    'at least 98% of delivered lab results fully correct': labs['fully correct'] / labs['delivered'] >= 0.98,
}
vs = b / 'validator' / 'summary.json'
if vs.exists():
    v = json.loads(vs.read_text())
    checks[f"HL7 validator finds no errors ({v['errors']} errors, {v['warnings']} warnings)"] = v['errors'] == 0
for name, ok in checks.items():
    print(('ok    ' if ok else 'FAIL  ') + name)
sys.exit(0 if all(checks.values()) else 1)
