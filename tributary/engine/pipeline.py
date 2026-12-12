"""The engine: take each HL7 v2 message in the order it arrived and turn it into FHIR R4.

For every message: read the header, check it against the rules for its type, drop resends,
work out who the patient is, map local codes and units, update the FHIR resources, and
send back an ACK. Messages that can't be trusted go to the dead-letter queue with the
reasons, instead of half-loading into someone's chart.
"""
from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .. import hl7v2 as v2
from . import mpi
from .fhir import Store

SUPPORTED = {'ADT^A01', 'ADT^A03', 'ADT^A04', 'ADT^A08', 'ORU^R01', 'VXU^V04'}
SOURCE_RANK = {'PASREG': 3, 'IMMSRX': 2, 'CLINLAB': 1}   # whose details win in the patient record
MAPS = Path(__file__).resolve().parent.parent / 'maps'


def load_lab_map() -> dict[str, dict]:
    with open(MAPS / 'lab_codes.csv') as f:
        return {r['local_code']: r for r in csv.DictReader(f)}


class Rejected(Exception):
    def __init__(self, ack: str, reasons: list[tuple[str, str]]):
        super().__init__(reasons)
        self.ack, self.reasons = ack, reasons   # reasons: (code, human explanation)


def _ts(seg: v2.Segment, pos: int, label: str, problems: list, comp_: int | None = None) -> datetime | None:
    raw = seg.get(pos, comp_) if comp_ else seg.get(pos)
    if not raw:
        return None
    try:
        return v2.parse_ts(raw)
    except ValueError:
        problems.append(('BAD_TIMESTAMP', f'{seg.name}-{pos} ({label}) is {raw!r}, which is not a real date and time'))
        return None


def check(msg: v2.Message) -> list[tuple[str, str]]:
    """Structural rules for the message types this interface accepts."""
    problems: list[tuple[str, str]] = []
    pid = msg.first('PID')
    if pid is None:
        return [('MISSING_PID', 'there is no PID segment, so the message cannot be tied to a patient')]
    if not any(r.split(v2.COMPONENT)[4:5] == ['MR'] for r in pid.reps(3)):
        problems.append(('MISSING_MRN', 'PID-3 has no medical record number (type MR)'))
    if not pid.get(5, 1):
        problems.append(('MISSING_NAME', 'PID-5 has no family name'))
    dob = pid.get(7)
    try:
        v2.parse_ts(dob) if dob else problems.append(('MISSING_DOB', 'PID-7 date of birth is empty'))
    except ValueError:
        problems.append(('BAD_TIMESTAMP', f'PID-7 (date of birth) is {dob!r}'))
    if pid.get(8) not in ('F', 'M', 'O', 'U', 'A', 'N', ''):
        problems.append(('BAD_CODE', f'PID-8 sex {pid.get(8)!r} is not in HL7 table 0001'))
    t = msg.type
    if t.startswith('ADT') or t == 'ORU^R01':
        pv1 = msg.first('PV1')
        if pv1 is None or not pv1.get(19, 1):
            problems.append(('MISSING_VISIT', 'PV1-19 visit number is missing'))
        elif pv1.get(2) not in ('O', 'E', 'I', 'P', 'R', 'B'):
            problems.append(('BAD_CODE', f'PV1-2 patient class {pv1.get(2)!r} is not in HL7 table 0004'))
        if pv1 is not None:
            _ts(pv1, 44, 'admit time', problems)
            _ts(pv1, 45, 'discharge time', problems)
    if t == 'ORU^R01':
        obr = msg.first('OBR')
        obxs = msg.all('OBX')
        if obr is None:
            problems.append(('MISSING_OBR', 'there is no OBR order segment'))
        else:
            _ts(obr, 7, 'collection time', problems)
        if not obxs:
            problems.append(('MISSING_OBX', 'there are no OBX results'))
        for o in obxs:
            if o.get(11) in ('F', 'C') and o.get(5) == '':
                problems.append(('EMPTY_RESULT', f'OBX {o.get(1)} ({o.get(3, 2)}) is marked final but has no value'))
            _ts(o, 14, 'observation time', problems)
    if t == 'VXU^V04':
        rxa = msg.first('RXA')
        if rxa is None or not rxa.get(5, 1):
            problems.append(('MISSING_VACCINE', 'RXA-5 vaccine code is missing'))
        else:
            if not _ts(rxa, 3, 'administration time', problems) and not any(p[0] == 'BAD_TIMESTAMP' for p in problems):
                problems.append(('MISSING_DATE', 'RXA-3 administration time is empty'))
    return problems


def ack(msg: v2.Message | None, code: str, text: str, now: datetime) -> str:
    m = msg.first('MSH') if msg else None
    to_app, to_fac, cid = (m.get(3), m.get(4), m.get(10)) if m else ('', '', '')
    return v2.SEGMENT_END.join([
        v2.msh('TRIBUTARY', 'HIE', 'ACK', f'ACK{cid}', now, to_app, to_fac),
        v2.segment('MSA', code, cid, v2.escape(text[:80])),
    ]) + v2.SEGMENT_END


def demographics(pid: v2.Segment) -> tuple[str, str, mpi.Demo, dict]:
    mrn, system, ssn = '', '', ''
    for r in pid.reps(3):
        c = [v2.unescape(x) for x in r.split(v2.COMPONENT)]
        c += [''] * (5 - len(c))
        if c[4] == 'MR' and not mrn:
            mrn, system = c[0], c[3]
        elif c[4] == 'SS':
            ssn = c[0]
    addr = {'line': pid.get(11, 1), 'city': pid.get(11, 3), 'state': pid.get(11, 4), 'postal': pid.get(11, 5)}
    demo = mpi.Demo(family=pid.get(5, 1), given=pid.get(5, 2), dob=pid.get(7)[:8], gender=pid.get(8), ssn=ssn,
                    postal=addr['postal'], phone=pid.get(13, 1), line=addr['line'])
    details = {'family': pid.get(5, 1), 'given': pid.get(5, 2), 'middle': pid.get(5, 3), 'dob': pid.get(7)[:8],
               'gender': pid.get(8), 'ssn': ssn, 'phone': pid.get(13, 1), 'marital': pid.get(16), **addr}
    return system, mrn, demo, details


def run(feed_path: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    lab_map = load_lab_map()
    index = mpi.Index()
    store = Store(lab_map)
    seen: dict[tuple[str, str], int] = {}
    events, dead, acks = [], [], []
    counts = Counter()

    for line in open(feed_path):
        item = json.loads(line)
        seq, raw, arrived = item['seq'], item['raw'], datetime.fromisoformat(item['arrived'])
        ev = {'seq': seq, 'arrived': item['arrived'], 'channel': item['channel']}
        msg = None
        try:
            try:
                msg = v2.parse(raw)
            except v2.ParseError as e:
                raise Rejected('AR', [('UNREADABLE', str(e))])
            ev['type'], ev['control_id'] = msg.type, msg.control_id
            if msg.type not in SUPPORTED:
                raise Rejected('AR', [('UNSUPPORTED_EVENT', f'{msg.type} is not an event this interface accepts')])
            key = (msg.first('MSH').get(3), msg.control_id)
            if key in seen:
                ev.update(outcome='duplicate', note=f'same control ID as message {seen[key]}; already processed, not applied again')
                acks.append({'seq': seq, 'ack': ack(msg, 'AA', 'duplicate; already processed', arrived)})
                counts['duplicate'] += 1
                events.append(ev)
                continue
            problems = check(msg)
            if problems:
                raise Rejected('AE', problems)
            seen[key] = seq
            system, mrn, demo, details = demographics(msg.first('PID'))
            dec = index.resolve(system, mrn, demo, seq)
            ev['patient'] = {'id': dec.eid, 'how': dec.how, 'record': f'{system}|{mrn}', 'score': dec.score,
                             'evidence': dec.evidence, 'candidate': dec.candidate}
            # The registration system is the source of truth for who someone is; others only fill gaps.
            store.patient(dec.eid, system, mrn, details, SOURCE_RANK.get(system, 0), arrived)
            created, lineage, warnings = store.apply(msg, dec.eid, seq)
            ev.update(outcome='accepted', resources=created, lineage=lineage, warnings=warnings)
            acks.append({'seq': seq, 'ack': ack(msg, 'AA', 'accepted', arrived)})
            counts['accepted'] += 1
            counts.update('warning:' + w['code'] for w in warnings)
        except Rejected as r:
            ev.update(outcome='rejected', ack=r.ack, reasons=[{'code': c, 'text': t} for c, t in r.reasons])
            dead.append({'seq': seq, 'arrived': item['arrived'], 'channel': item['channel'], 'ack': r.ack,
                         'reasons': ev['reasons'], 'raw': raw})
            acks.append({'seq': seq, 'ack': ack(msg, r.ack, r.reasons[0][1], arrived)})
            counts['rejected'] += 1
            counts.update('reason:' + c for c, _ in r.reasons)
        events.append(ev)

    resources = store.export()
    validation = store.validate(resources)
    fdir = out_dir / 'fhir'
    fdir.mkdir(exist_ok=True)
    for rtype, items in resources.items():
        with open(fdir / f'{rtype}.ndjson', 'w') as f:
            for r in items:
                f.write(json.dumps(r) + '\n')
    _dump(out_dir / 'events.ndjson', events)
    _dump(out_dir / 'dead_letters.ndjson', dead)
    _dump(out_dir / 'acks.ndjson', acks)
    (out_dir / 'review.json').write_text(json.dumps(index.review, indent=1))
    (out_dir / 'gaps.json').write_text(json.dumps(store.gaps, indent=1))
    (out_dir / 'merge_requests.json').write_text(json.dumps(store.duplicates(), indent=1))
    (out_dir / 'validation.json').write_text(json.dumps(validation, indent=1))
    summary = {'messages': len(events), **counts, 'people': len(resources['Patient']),
               'resources': {k: len(v) for k, v in resources.items()}, 'needs_review': len(index.review), 'merge_requests': len(store.duplicates()),
               'fhir_invalid': validation['invalid'], 'fhir_checked': validation['checked'],
               'feed_sha256': hashlib.sha256(feed_path.read_bytes()).hexdigest()[:16],
               'ran_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
    (out_dir / 'summary.json').write_text(json.dumps(summary, indent=1))
    return summary


def _dump(path: Path, rows: list[dict]) -> None:
    with open(path, 'w') as f:
        for r in rows:
            f.write(json.dumps(r) + '\n')
