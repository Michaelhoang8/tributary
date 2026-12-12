"""Prepare input for, and summarise the output of, HL7's official FHIR validator (validator_cli.jar).

  python tools/hl7_validator.py prepare     one collection Bundle per patient in build/validator/in/
  python tools/hl7_validator.py summarize   build/validator/outcome.json -> build/validator/summary.json

The validator itself runs in CI (see .github/workflows/pipeline.yml).
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FHIR = ROOT / 'build' / 'out' / 'fhir'
VDIR = ROOT / 'build' / 'validator'
BASE = 'https://tributary.example/fhir'


def prepare() -> None:
    inp = VDIR / 'in'
    shutil.rmtree(inp, ignore_errors=True)
    inp.mkdir(parents=True)
    by_patient: dict[str, list[dict]] = defaultdict(list)
    for rtype in ('Patient', 'Encounter', 'DiagnosticReport', 'Observation', 'Immunization'):
        for line in open(FHIR / f'{rtype}.ndjson'):
            r = json.loads(line)
            ref = r['id'] if rtype == 'Patient' else (r.get('subject') or r.get('patient'))['reference'].split('/')[1]
            by_patient[ref].append(r)
    n = 0
    for pid, items in sorted(by_patient.items()):
        bundle = {'resourceType': 'Bundle', 'id': f'chart-{pid}', 'type': 'collection',
                  'entry': [{'fullUrl': f'{BASE}/{r["resourceType"]}/{r["id"]}', 'resource': r} for r in items]}
        (inp / f'{pid}.json').write_text(json.dumps(bundle))
        n += len(items)
    print(f'prepared {len(by_patient)} bundles holding {n} resources')
    terminology()


def terminology() -> None:
    """Our own code systems, given to the validator with -ig so local codes are checked too."""
    import csv
    ig = VDIR / 'ig'
    shutil.rmtree(ig, ignore_errors=True)
    ig.mkdir(parents=True)
    with open(ROOT / 'build' / 'feed' / 'lab_catalogue.csv') as f:
        concepts = [{'code': r['local_code'], 'display': r['local_name']} for r in csv.DictReader(f)]
    lab = {'resourceType': 'CodeSystem', 'id': 'meridian-lab-codes', 'url': 'https://tributary.example/CodeSystem/meridian-lab-codes',
           'version': '2024-12', 'name': 'MeridianLabCodes', 'title': 'Meridian Reference Lab local test codes', 'status': 'active',
           'experimental': True, 'publisher': 'tributary (fictional lab)', 'caseSensitive': True,
           'description': 'The lab catalogue as published when the feed went live. It is a fragment: the lab has since added codes it did not announce.',
           'content': 'fragment', 'count': len(concepts), 'concept': concepts}
    tags = {'resourceType': 'CodeSystem', 'id': 'engine-tags', 'url': 'https://tributary.example/CodeSystem/engine-tags', 'version': '1',
            'name': 'EngineTags', 'title': 'tributary engine tags', 'status': 'active', 'experimental': True, 'caseSensitive': True,
            'content': 'complete', 'concept': [{'code': 'unmapped-local-code', 'display': 'Local code with no LOINC mapping'}]}
    for cs in (lab, tags):
        (ig / f"CodeSystem-{cs['id']}.json").write_text(json.dumps(cs, indent=1))
    print(f'wrote {len(concepts)} local lab codes as a CodeSystem')


def _outcomes(node):
    if isinstance(node, dict):
        if node.get('resourceType') == 'OperationOutcome':
            yield node
        for v in node.values():
            yield from _outcomes(v)
    elif isinstance(node, list):
        for v in node:
            yield from _outcomes(v)


def _shape(text: str) -> str:
    """Group messages that differ only in ids, numbers or quoted values."""
    text = re.sub(r"'[^']*'", "'…'", text)
    text = re.sub(r'"[^"]*"', '"…"', text)
    text = re.sub(r'\b(p|e|o|r|i)-?[0-9a-z]{5,}(-\d+)?\b', '{id}', text)
    text = re.sub(r'\d+', 'n', text)
    return text[:220]


def summarize() -> None:
    raw = json.loads((VDIR / 'outcome.json').read_text())
    sev = Counter()
    groups: dict[tuple[str, str], dict] = {}
    files = 0
    for oo in _outcomes(raw):
        files += 1
        for iss in oo.get('issue', []):
            s = iss.get('severity', 'information')
            text = (iss.get('details') or {}).get('text') or iss.get('diagnostics') or ''
            if s == 'information' and text.strip().lower() in ('all ok', 'no issues detected during validation'):
                continue
            sev[s] += 1
            where = (iss.get('expression') or iss.get('location') or [''])[0]
            key = (s, _shape(text))
            g = groups.setdefault(key, {'severity': s, 'message': text[:300], 'count': 0, 'example': where})
            g['count'] += 1
    order = {'fatal': 0, 'error': 1, 'warning': 2, 'information': 3}
    top = sorted(groups.values(), key=lambda g: (order.get(g['severity'], 9), -g['count']))
    mode = (VDIR / 'mode.txt').read_text().strip() if (VDIR / 'mode.txt').exists() else ''
    summary = {'validator': 'HL7 FHIR Validator 7.0.10 (validator_cli.jar), FHIR 4.0.1', 'terminology': mode,
               'bundles': files, 'resources': sum(1 for p in FHIR.glob('*.ndjson') for _ in open(p)),
               'errors': sev['fatal'] + sev['error'], 'warnings': sev['warning'], 'information': sev['information'],
               'groups': top[:40]}
    (VDIR / 'summary.json').write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != 'groups'}))
    for g in top[:15]:
        print(f"  {g['severity']:<11} {g['count']:>6}  {g['message'][:150]}")


if __name__ == '__main__':
    {'prepare': prepare, 'summarize': summarize}[sys.argv[1]]()
