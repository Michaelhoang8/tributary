"""Grade the engine against the ground truth, using the answer key the engine never saw."""
from __future__ import annotations

import itertools
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from .simulate import SI_UNITS


def _nd(path: Path) -> list[dict]:
    return [json.loads(l) for l in open(path)]


def _same_instant(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    return datetime.fromisoformat(a) == datetime.fromisoformat(b)


def run(build: Path) -> dict:
    truth = json.loads((build / 'truth.json').read_text())
    key = {k['seq']: k for k in _nd(build / 'feed' / 'answer_key.ndjson')}
    records = json.loads((build / 'feed' / 'records_key.json').read_text())
    events = {e['seq']: e for e in _nd(build / 'out' / 'events.ndjson')}
    res = {}
    for rtype in ('Patient', 'Encounter', 'Observation', 'Immunization', 'DiagnosticReport'):
        res[rtype] = {r['id']: r for r in _nd(build / 'out' / 'fhir' / f'{rtype}.ndjson')}

    # ── fault handling ─────────────────────────────────────────────────
    faults = Counter()
    false_rejects, missed = [], []
    for seq, k in key.items():
        e = events[seq]
        bad = [f for f in k['faults'] if f != 'duplicate']
        if 'duplicate' in k['faults']:
            faults['duplicates sent'] += 1
            faults['duplicates caught'] += e['outcome'] == 'duplicate'
        elif bad:
            faults['broken sent'] += 1
            if e['outcome'] == 'rejected':
                faults['broken rejected'] += 1
            else:
                missed.append({'seq': seq, 'faults': bad, 'outcome': e['outcome']})
        else:
            faults['clean sent'] += 1
            if e['outcome'] != 'accepted':
                false_rejects.append({'seq': seq, 'outcome': e['outcome'], 'reasons': e.get('reasons')})
    faults['clean rejected'] = len(false_rejects)

    # ── identity ───────────────────────────────────────────────────────
    engine_of: dict[str, str] = {}
    for e in events.values():
        if e.get('patient'):
            engine_of[e['patient']['record']] = e['patient']['id']
    recs = [r for r in records if r in engine_of]
    tp = fp = fn = 0
    merges, splits = [], []
    for a, b in itertools.combinations(recs, 2):
        same_truth = records[a]['person'] == records[b]['person']
        same_engine = engine_of[a] == engine_of[b]
        if same_truth and same_engine:
            tp += 1
        elif same_engine:
            fp += 1
            merges.append([a, b])
        elif same_truth:
            fn += 1
            splits.append({'records': [a, b], 'quirks': records[a]['quirks'] + records[b]['quirks']})
    identity = {'records': len(recs), 'people_in_truth': len({records[r]['person'] for r in recs}),
                'people_in_engine': len(set(engine_of[r] for r in recs)), 'pairs_linked_correctly': tp,
                'wrong_merges': fp, 'missed_links': fn,
                'precision': round(tp / (tp + fp), 4) if tp + fp else 1.0, 'recall': round(tp / (tp + fn), 4) if tp + fn else 1.0,
                'wrong_merge_examples': merges[:10], 'missed_link_examples': splits[:10]}
    hard = [r for r in recs if records[r]['quirks']]
    identity['records_with_quirks'] = len(hard)

    # Which engine person stands for which true person (by majority of their records).
    votes = defaultdict(Counter)
    for r in recs:
        votes[engine_of[r]][records[r]['person']] += 1
    person_of = {eid: c.most_common(1)[0][0] for eid, c in votes.items()}

    # ── demographics ───────────────────────────────────────────────────
    fields = Counter()
    demo_errors = []
    for eid, p in res['Patient'].items():
        t = truth['people'][person_of[eid]]
        name = p['name'][0]
        addr = (p.get('address') or [{}])[0]
        checks = {'family name': name.get('family') == t['family'], 'first name': (name.get('given') or [''])[0] == t['given'][0],
                  'birth date': p.get('birthDate') == t['birth_date'], 'sex': p.get('gender') == t['gender'],
                  'street': (addr.get('line') or [''])[0] == t['line'], 'postal code': addr.get('postalCode') == t['postal'],
                  'phone': (p.get('telecom') or [{}])[0].get('value') == t['phone']}
        for k, ok in checks.items():
            fields[k + ':ok' if ok else k + ':wrong'] += 1
            if not ok and len(demo_errors) < 12:
                demo_errors.append({'patient': eid, 'field': k})
    demographics = {k: {'correct': fields[k + ':ok'], 'of': fields[k + ':ok'] + fields[k + ':wrong']}
                    for k in ('family name', 'first name', 'birth date', 'sex', 'street', 'postal code', 'phone')}

    # ── visits ─────────────────────────────────────────────────────────
    enc_of: dict[str, str] = {}
    for seq, k in key.items():
        e = events[seq]
        if e['outcome'] == 'accepted' and k.get('visit'):
            enc = next((x.split('/')[1] for x in e['resources'] if x.startswith('Encounter/')), None)
            if enc:
                enc_of.setdefault(k['visit'], enc)
    vis = Counter()
    vis_errors = []
    for vid, t in truth['visits'].items():
        vis['in truth'] += 1
        enc = res['Encounter'].get(enc_of.get(vid, ''))
        if not enc:
            vis['missing'] += 1
            continue
        vis['delivered'] += 1
        ok = {'class': enc['class']['code'] == t['cls'],
              'start': _same_instant(enc.get('period', {}).get('start'), t['start']),
              'type': ((enc.get('type') or [{}])[0].get('coding') or [{}])[0].get('code') == t['type_code'],
              'patient': person_of.get(enc['subject']['reference'].split('/')[1]) == t['patient']}
        if t['cls'] in ('EMER', 'IMP'):
            ok['end'] = _same_instant(enc.get('period', {}).get('end'), t['end'])
        for f, good in ok.items():
            vis[f + (':ok' if good else ':wrong')] += 1
            if not good and len(vis_errors) < 12:
                vis_errors.append({'visit': vid, 'encounter': enc['id'], 'field': f})
        vis['fully correct'] += all(ok.values())

    # ── lab results ────────────────────────────────────────────────────
    labs = Counter()
    lab_errors = []
    obs_of: dict[str, str] = {}
    for seq, k in key.items():
        e = events[seq]
        if k['kind'] == 'ORU' and e['outcome'] == 'accepted':
            obs = [x.split('/')[1] for x in e['resources'] if x.startswith('Observation/')]
            for tid, oid in zip(k['results'], obs):
                obs_of.setdefault(tid, oid)
    for tid, t in truth['results'].items():
        labs['in truth'] += 1
        o = res['Observation'].get(obs_of.get(tid, ''))
        if not o:
            labs['missing'] += 1
            continue
        labs['delivered'] += 1
        codes = {c['system']: c['code'] for c in o['code']['coding']}
        ok = {'LOINC code': codes.get('http://loinc.org') == t['loinc'],
              'time': _same_instant(o.get('effectiveDateTime'), t['effective']),
              'patient': person_of.get(o['subject']['reference'].split('/')[1]) == t['patient'],
              'visit': o.get('encounter', {}).get('reference', '').split('/')[-1] == enc_of.get(t['visit'])}
        if t['kind'] == 'quantity':
            q = o.get('valueQuantity') or {}
            si = SI_UNITS.get(t['loinc'])
            tol = (0.5 * 10 ** -si[2] * si[1] * 1.001) if si else 0.0051
            ok['value'] = q.get('value') is not None and abs(q['value'] - t['value']) <= tol + 1e-9
            ok['unit'] = q.get('unit') == t['unit']
            if si and ok['value']:
                labs['converted from SI units'] += 1
        elif t['kind'] == 'coded':
            ok['value'] = (o.get('valueCodeableConcept') or {}).get('coding', [{}])[0].get('code') == t['code']
        else:
            ok['value'] = o.get('valueString') == t['text']
        for f, good in ok.items():
            labs[f + (':ok' if good else ':wrong')] += 1
            if not good and len(lab_errors) < 15:
                lab_errors.append({'result': tid, 'observation': o['id'], 'field': f})
        labs['fully correct'] += all(ok.values())

    # ── vaccinations ───────────────────────────────────────────────────
    vac = Counter()
    for seq, k in key.items():
        e = events[seq]
        if k['kind'] == 'VXU' and e['outcome'] == 'accepted':
            iid = next(x.split('/')[1] for x in e['resources'] if x.startswith('Immunization/'))
            t = truth['vaccinations'][k['vaccination']]
            i = res['Immunization'][iid]
            good = (i['vaccineCode']['coding'][0]['code'] == t['cvx'] and _same_instant(i['occurrenceDateTime'], t['date'])
                    and person_of.get(i['patient']['reference'].split('/')[1]) == t['patient'])
            vac['fully correct'] += good
            vac['delivered'] += 1
    vac['in truth'] = len(truth['vaccinations'])
    vac['missing'] = vac['in truth'] - vac['delivered']

    def tidy(c: Counter) -> dict:
        out = {k: v for k, v in c.items() if ':' not in k}
        for k in sorted({k.split(':')[0] for k in c if ':' in k}):
            out[k] = {'correct': c[k + ':ok'], 'of': c[k + ':ok'] + c[k + ':wrong']}
        return out

    identity['threshold_sweep'] = sweep(build, records)

    score = {'faults': dict(faults), 'missed_faults': missed, 'false_rejects': false_rejects[:20], 'identity': identity,
             'demographics': demographics, 'demographic_errors': demo_errors, 'visits': tidy(vis), 'visit_errors': vis_errors,
             'labs': tidy(labs), 'lab_errors': lab_errors, 'vaccinations': dict(vac)}
    (build / 'score.json').write_text(json.dumps(score, indent=1))
    return {'faults': dict(faults), 'identity': {k: identity[k] for k in ('precision', 'recall', 'wrong_merges', 'missed_links', 'people_in_truth', 'people_in_engine')},
            'labs_fully_correct': f"{labs['fully correct']}/{labs['delivered']}", 'visits_fully_correct': f"{vis['fully correct']}/{vis['delivered']}",
            'vaccinations_fully_correct': f"{vac['fully correct']}/{vac['delivered']}"}


def sweep(build: Path, records: dict) -> list[dict]:
    """Replay patient matching over the accepted messages at different link thresholds."""
    from . import hl7v2 as v2
    from .engine import mpi
    from .engine.pipeline import demographics
    events = {e['seq']: e for e in _nd(build / 'out' / 'events.ndjson')}
    feed = [json.loads(l) for l in open(build / 'feed' / 'feed.ndjson')]
    rows = []
    saved = mpi.LINK, mpi.REVIEW
    try:
        for link in (5, 6, 7, 8, 9, 10, 10.5, 11, 12, 13, 14, 15, 16):
            mpi.LINK, mpi.REVIEW = link, min(saved[1], link)
            idx = mpi.Index()
            of = {}
            for item in feed:
                if events[item['seq']]['outcome'] != 'accepted':
                    continue
                system, mrn, demo, _ = demographics(v2.parse(item['raw']).first('PID'))
                of[f'{system}|{mrn}'] = idx.resolve(system, mrn, demo, item['seq']).eid
            tp = fp = fn = 0
            for a, b in itertools.combinations(sorted(of), 2):
                st, se = records[a]['person'] == records[b]['person'], of[a] == of[b]
                tp += st and se
                fp += se and not st
                fn += st and not se
            rows.append({'link_at': link, 'wrong_merges': fp, 'missed_links': fn, 'precision': round(tp / (tp + fp), 4) if tp + fp else 1.0,
                         'recall': round(tp / (tp + fn), 4) if tp + fn else 1.0, 'people': len(set(of.values()))})
    finally:
        mpi.LINK, mpi.REVIEW = saved
    return rows
