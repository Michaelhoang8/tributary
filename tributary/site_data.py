"""Collect what the console shows into site/data/console.json (and copy the FHIR output for download)."""
from __future__ import annotations

import json
import shutil
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

CHANNELS = ['PASREG', 'CLINLAB', 'IMMSRX']
OUTCOMES = ['accepted', 'duplicate', 'rejected']
SERIES = {'4548-4': 'Hemoglobin A1c', '2339-0': 'Glucose', '33914-3': 'eGFR', '2093-3': 'Total cholesterol',
          '18262-6': 'LDL cholesterol', '2085-9': 'HDL cholesterol', '38483-4': 'Creatinine', '2160-0': 'Creatinine',
          '2345-7': 'Glucose', '6299-2': 'Urea nitrogen', '3094-0': 'Urea nitrogen'}


def _nd(p: Path) -> list[dict]:
    return [json.loads(l) for l in open(p)]


def build(root: Path, site: Path) -> dict:
    b = root / 'build'
    events = _nd(b / 'out' / 'events.ndjson')
    feed = {f['seq']: f for f in _nd(b / 'feed' / 'feed.ndjson')}
    res = {t: {r['id']: r for r in _nd(b / 'out' / 'fhir' / f'{t}.ndjson')}
           for t in ('Patient', 'Encounter', 'Observation', 'DiagnosticReport', 'Immunization')}
    score = json.loads((b / 'score.json').read_text())
    summary = json.loads((b / 'out' / 'summary.json').read_text())

    t0 = datetime.fromisoformat(events[0]['arrived'])
    replay = []
    for e in events:
        mins = int((datetime.fromisoformat(e['arrived']) - t0).total_seconds() // 60)
        replay.append([mins, CHANNELS.index(e['channel']), OUTCOMES.index(e['outcome']), int(bool(e.get('warnings')))])

    def name(pid: str) -> str:
        p = res['Patient'].get(pid)
        if not p:
            return pid
        n = p['name'][0]
        return f"{' '.join(n.get('given', [])[:1])} {n.get('family', '')}".strip()

    def example(e: dict, title: str, why: str) -> dict:
        out = {'seq': e['seq'], 'title': title, 'why': why, 'arrived': e['arrived'], 'channel': e['channel'],
               'type': e.get('type'), 'raw': feed[e['seq']]['raw'].lstrip('﻿'), 'bom': feed[e['seq']]['raw'].startswith('﻿'),
               'outcome': e['outcome'], 'reasons': e.get('reasons'), 'note': e.get('note'), 'warnings': e.get('warnings', []),
               'lineage': e.get('lineage', []), 'patient': e.get('patient'), 'resources': []}
        if out['patient']:
            out['patient'] = {**out['patient'], 'name': name(out['patient']['id'])}
            if out['patient'].get('candidate'):
                out['patient']['candidate_name'] = name(out['patient']['candidate'])
        shown = Counter()
        for ref in e.get('resources', []):
            t, i = ref.split('/')
            if t in res and i in res[t] and shown[t] < (2 if t == 'Observation' else 1):
                shown[t] += 1
                out['resources'].append(res[t][i])
        return out

    def first(pred):
        return next((e for e in events if pred(e)), None)

    picks = [
        (lambda e: e.get('type') == 'ORU^R01' and any('×' in l[1] for l in e.get('lineage', [])) and e['patient']['how'] == 'known record',
         'A lab panel in SI units', 'The lab reports chemistry in mmol/L and µmol/L. The LOINC codes it maps to are mass per volume, so the engine converts each value and keeps both codes.'),
        (lambda e: any('swapped' in p[0] for p in (e.get('patient') or {}).get('evidence', [])),
         'Day and month swapped', 'The lab typed this birthday with the day and month reversed. The other details agree strongly enough that the record still joins the right person.'),
        (lambda e: any('nickname' in p[0] for p in (e.get('patient') or {}).get('evidence', [])),
         'Matched through a nickname', 'The pharmacy knows this person by a short form of their first name. The nickname table lets it count as a match.'),
        (lambda e: (e.get('patient') or {}).get('how') == 'new person, needs review',
         'Close, but not linked', 'Same name, same address and phone, different birthday: a parent and child, or a typo? The engine will not guess. It keeps them apart and asks a person.'),
        (lambda e: e.get('type') == 'ADT^A08',
         'A typo corrected', 'Registration sent an update (A08) a few hours after the visit with the first name fixed. The newer value from the same record replaces the typo.'),
        (lambda e: any(w['code'] == 'UNMAPPED_CODE' for w in e.get('warnings', [])),
         'A code nobody told us about', 'From June 2026 the lab started using new local codes for two tests. The results are kept with the lab\'s own code and flagged for the terminology team instead of being dropped.'),
        (lambda e: e['outcome'] == 'duplicate',
         'Sent twice', 'Same sender, same control ID as an earlier message. It is acknowledged so the sender stops retrying, and not applied again.'),
        (lambda e: e['outcome'] == 'rejected' and e['reasons'][0]['code'] == 'EMPTY_RESULT',
         'A final result with no value', 'Marked final but empty. Loading the rest of the panel would make the empty one look like it was never ordered, so the whole message goes back to the lab.'),
        (lambda e: e['outcome'] == 'rejected' and e['reasons'][0]['code'] == 'BAD_TIMESTAMP',
         'A date that does not exist', '31 February. The engine rejects the message rather than guess which date was meant.'),
        (lambda e: e['outcome'] == 'rejected' and e['reasons'][0]['code'] == 'MISSING_PID',
         'No patient segment', 'Without PID there is no way to know whose record this is.'),
        (lambda e: e['outcome'] == 'rejected' and e['reasons'][0]['code'] == 'UNSUPPORTED_EVENT',
         'An event this feed was never set up for', 'ADT^A31 (update person information) is not part of this interface\'s agreement with registration, so it is refused with AR.'),
        (lambda e: e['outcome'] == 'rejected' and e['reasons'][0]['code'] == 'UNREADABLE',
         'Unreadable header', 'A byte-order mark and the wrong subcomponent separator. Nothing after MSH can be trusted.'),
    ]
    examples = [example(e, t, w) for p, t, w in picks if (e := first(p))]

    # Rebuilt charts, from the FHIR output only.
    per = defaultdict(lambda: {'visits': [], 'labs': defaultdict(list), 'vaccines': [], 'n_labs': 0})
    for enc in res['Encounter'].values():
        p = enc['subject']['reference'].split('/')[1]
        ty = ((enc.get('type') or [{}])[0].get('coding') or [{}])[0].get('display', '')
        per[p]['visits'].append([enc.get('period', {}).get('start', '')[:10], enc['class']['code'], ty.replace(' (procedure)', '').replace(' (finding)', '')])
    for o in res['Observation'].values():
        p = o['subject']['reference'].split('/')[1]
        per[p]['n_labs'] += 1
        loinc = next((c['code'] for c in o['code']['coding'] if c['system'] == 'http://loinc.org'), None)
        if loinc in SERIES and 'valueQuantity' in o:
            per[p]['labs'][SERIES[loinc]].append([o['effectiveDateTime'][:10], round(o['valueQuantity']['value'], 2), o['valueQuantity']['unit']])
    for i in res['Immunization'].values():
        p = i['patient']['reference'].split('/')[1]
        per[p]['vaccines'].append([i['occurrenceDateTime'][:10], i['vaccineCode']['text']])
    people = []
    for pid, p in sorted(res['Patient'].items()):
        d = per[pid]
        people.append({'id': pid, 'name': name(pid), 'gender': p.get('gender'), 'birthDate': p.get('birthDate'),
                       'city': (p.get('address') or [{}])[0].get('city', ''),
                       'records': [{'system': i['system'].rsplit('/', 1)[-1], 'value': i['value']} for i in p['identifier'] if 'us-ssn' not in i['system']],
                       'visits': sorted(d['visits']), 'labs': {k: sorted(v) for k, v in d['labs'].items()},
                       'vaccines': sorted(d['vaccines']), 'n_labs': d['n_labs']})

    review = json.loads((b / 'out' / 'review.json').read_text())
    for r in review:
        r['new_name'], r['match_name'] = name(r['new_person']), name(r['possible_match'])
    merges = json.loads((b / 'out' / 'merge_requests.json').read_text())
    for m in merges:
        m['name'] = name(m['patient'])
    console = {
        'summary': summary, 'score': {k: v for k, v in score.items() if k not in ('false_rejects', 'missed_faults')},
        'replay': {'start': events[0]['arrived'], 'end': events[-1]['arrived'], 'channels': CHANNELS, 'outcomes': OUTCOMES, 'rows': replay},
        'reasons': Counter(r['code'] for e in events if e['outcome'] == 'rejected' for r in e['reasons'][:1]),
        'warnings': Counter(w['code'] for e in events for w in e.get('warnings', [])),
        'gaps': json.loads((b / 'out' / 'gaps.json').read_text()),
        'review': review, 'merges': merges, 'validation': json.loads((b / 'out' / 'validation.json').read_text()),
        'examples': examples, 'people': people,
        'hl7_validator': json.loads((b / 'validator' / 'summary.json').read_text()) if (b / 'validator' / 'summary.json').exists() else None,
    }
    (site / 'data').mkdir(parents=True, exist_ok=True)
    (site / 'data' / 'console.json').write_text(json.dumps(console, separators=(',', ':')))
    fdir = site / 'fhir'
    fdir.mkdir(exist_ok=True)
    for f in (b / 'out' / 'fhir').glob('*.ndjson'):
        shutil.copy(f, fdir / f.name)
    return {'examples': len(examples), 'people': len(people), 'bytes': (site / 'data' / 'console.json').stat().st_size}
