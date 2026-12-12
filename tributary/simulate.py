"""Three fictional hospital systems reporting on the ground-truth patients as HL7 v2.5.1.

  PASREG   patient administration (registration): ADT^A01/A03/A04/A08
  CLINLAB  a reference laboratory: ORU^R01, local test codes, SI units for chemistry
  IMMSRX   a community pharmacy's immunization system: VXU^V04, nightly batches

Each system keeps its own medical record numbers and its own (imperfect) copy of the
patient's details, the way separate systems do. A seeded fault injector then adds the
problems an interface engine meets in practice. Every quirk and fault is written to an
answer key that only the scorer reads.
"""
from __future__ import annotations

import csv
import hashlib
import json
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import hl7v2 as v2
from .truth import Truth, Person

SEED = 20261212

SENDERS = {
    'PASREG': 'NORTHGATE HEALTH',
    'CLINLAB': 'MERIDIAN REFERENCE LAB',
    'IMMSRX': 'HARBOUR COMMUNITY PHARMACY',
}

# The registration interface is down for most of a day; its queue drains in one burst afterwards.
OUTAGE = (datetime(2025, 8, 14, 7, 30, tzinfo=timezone.utc), datetime(2025, 8, 15, 1, 45, tzinfo=timezone.utc))
# From this day the lab starts sending two new local codes nobody told the interface team about.
NEW_CODES_FROM = datetime(2026, 6, 1, tzinfo=timezone.utc)

# The lab reports these chemistry results in SI units. value_SI = value_conventional / factor.
SI_UNITS = {
    '2339-0': ('mmol/L', 18.016, 1), '2345-7': ('mmol/L', 18.016, 1),           # glucose
    '6299-2': ('mmol/L', 2.801, 1), '3094-0': ('mmol/L', 2.801, 1),             # urea nitrogen as urea
    '38483-4': ('umol/L', 1 / 88.42, 0), '2160-0': ('umol/L', 1 / 88.42, 0),    # creatinine
    '49765-1': ('mmol/L', 4.008, 2), '17861-6': ('mmol/L', 4.008, 2),           # calcium
    '2093-3': ('mmol/L', 38.67, 2), '18262-6': ('mmol/L', 38.67, 2), '2085-9': ('mmol/L', 38.67, 2),  # cholesterol
    '2571-8': ('mmol/L', 88.57, 2),                                             # triglycerides
}
NICKNAMES = {'William': 'Bill', 'Robert': 'Bob', 'Richard': 'Rick', 'James': 'Jim', 'Joseph': 'Joe', 'Thomas': 'Tom',
             'Margaret': 'Peggy', 'Elizabeth': 'Liz', 'Katherine': 'Kate', 'Jennifer': 'Jen', 'Michael': 'Mike',
             'Christopher': 'Chris', 'Daniel': 'Dan', 'Matthew': 'Matt', 'Anthony': 'Tony', 'Patricia': 'Pat',
             'Steven': 'Steve', 'Andrew': 'Andy', 'Rebecca': 'Becky', 'Samantha': 'Sam', 'Alexander': 'Alex',
             'Benjamin': 'Ben', 'Nicholas': 'Nick', 'Jonathan': 'Jon', 'Timothy': 'Tim', 'Gregory': 'Greg',
             'Kenneth': 'Ken', 'Donald': 'Don', 'Ronald': 'Ron', 'Edward': 'Ed', 'Susan': 'Sue', 'Deborah': 'Debbie',
             'Barbara': 'Barb', 'Victoria': 'Vicky', 'Jacqueline': 'Jackie', 'Abigail': 'Abby', 'Zachary': 'Zach',
             'Lawrence': 'Larry', 'Frederick': 'Fred', 'Raymond': 'Ray', 'Gerald': 'Jerry', 'Theodore': 'Ted'}

CLASS_TO_PV1 = {'AMB': ('O', ''), 'EMER': ('E', ''), 'IMP': ('I', ''), 'HH': ('O', 'HH'), 'VR': ('O', 'VR')}


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def _rng(*parts: object) -> random.Random:
    """A stable random stream per (purpose, entity), so one change doesn't reshuffle everything."""
    h = hashlib.sha256(('|'.join(map(str, (SEED, *parts)))).encode()).digest()
    return random.Random(int.from_bytes(h[:8], 'big'))


def _typo(word: str, r: random.Random) -> str:
    if len(word) < 4:
        return word
    i = r.randrange(1, len(word) - 2)
    return word[:i] + word[i + 1] + word[i] + word[i + 2:]


# ── how each system knows a person ───────────────────────────────────────────

@dataclass
class Record:
    """One system's record of one person."""
    sender: str
    mrn: str
    person: str
    family: str
    given: str
    middle: str
    gender: str
    dob: str          # YYYYMMDD as that system holds it
    ssn: str
    line: str
    city: str
    state: str
    postal: str
    phone: str
    marital: str
    quirks: list[str] = field(default_factory=list)


def _records(t: Truth) -> dict[tuple[str, str], list[Record]]:
    """(sender, person id) -> that system's records. Registration sometimes has two for one person."""
    out: dict[tuple[str, str], list[Record]] = {}
    seq = {s: 0 for s in SENDERS}

    def mrn(sender: str) -> str:
        seq[sender] += 1
        r = _rng('mrn', sender, seq[sender])
        return {'PASREG': f'N{r.randrange(10**6, 10**7)}', 'CLINLAB': f'ML{r.randrange(10**5, 10**6)}',
                'IMMSRX': f'{r.randrange(10**8, 10**9)}'}[sender]

    for p in t.people.values():
        dob = p.birth_date.replace('-', '')
        given, middle = p.given[0], (p.given[1] if len(p.given) > 1 else '')
        # Registration: the most complete record. SSN often, but not always, collected.
        r = _rng('reg', p.id)
        reg = Record('PASREG', mrn('PASREG'), p.id, p.family, given, middle, p.gender[0].upper(), dob,
                     p.ssn if r.random() < 0.85 else '', p.line, p.city, p.state, p.postal, p.phone, p.marital)
        if not reg.ssn:
            reg.quirks.append('no SSN on file')
        recs = [reg]
        if r.random() < 0.06:
            # A second registration for the same person, typed by another clerk: the classic duplicate.
            dup = Record('PASREG', mrn('PASREG'), p.id, p.family, given, middle, reg.gender, dob, '',
                         p.line, p.city, p.state, p.postal, p.phone, p.marital, ['duplicate registration'])
            if r.random() < 0.5 and given in NICKNAMES:
                dup.given = NICKNAMES[given]
                dup.quirks.append('nickname')
            else:
                dup.family = _typo(p.family, r)
                dup.quirks.append('surname typo')
            recs.append(dup)
        out[('PASREG', p.id)] = recs

        # Lab: upper-case names, no middle name, no SSN, sometimes a transposed date of birth.
        r = _rng('lab', p.id)
        lab = Record('CLINLAB', mrn('CLINLAB'), p.id, p.family.upper(), given.upper(), '', reg.gender, dob, '',
                     '', '', '', p.postal, '', '')
        y, m, d = dob[:4], dob[4:6], dob[6:]
        if int(d) <= 12 and m != d and r.random() < 0.15:
            lab.dob = y + d + m
            lab.quirks.append('day and month swapped')
        if r.random() < 0.05:
            lab.family = _typo(lab.family, r)
            lab.quirks.append('surname typo')
        out[('CLINLAB', p.id)] = [lab]

        # Pharmacy: knows the phone number; sometimes a nickname or an old address.
        r = _rng('imm', p.id)
        imm = Record('IMMSRX', mrn('IMMSRX'), p.id, p.family, given, middle, reg.gender, dob, '',
                     p.line, p.city, p.state, p.postal, p.phone, '')
        if given in NICKNAMES and r.random() < 0.3:
            imm.given = NICKNAMES[given]
            imm.quirks.append('nickname')
        if r.random() < 0.10:
            imm.line, imm.postal = f'{r.randrange(10, 999)} {r.choice(["Elm", "Oak", "Cedar", "Birch"])} St', f'0{r.randrange(1000, 2799)}'
            imm.quirks.append('old address')
        out[('IMMSRX', p.id)] = [imm]
    return out


# ── lab code catalogue ───────────────────────────────────────────────────────

def lab_catalogue(t: Truth) -> list[dict]:
    """The lab's own test codes. Built once from the LOINC codes it reports, as a lab's catalogue would be."""
    by_loinc: dict[str, str] = {}
    for x in list(t.results.values()) + list(t.reports.values()):
        by_loinc.setdefault(x.loinc, x.display)
    rows, used = [], set()
    for loinc, display in sorted(by_loinc.items()):
        words = [w for w in display.replace('[', ' ').replace(']', ' ').replace('/', ' ').replace(',', ' ').split()
                 if w[0].isalpha() and w.lower() not in {'in', 'of', 'by', 'or', 'and', 'the', 'test', 'strip', 'mass', 'volume', 'moles', 'presence'}]
        base = ''.join(w[0] for w in words[:4]).upper() or 'T'
        spec = 'U' if 'Urine' in display else 'B' if 'Blood' in display else 'S' if 'Serum' in display else ''
        code = f'{base}{"-" + spec if spec else ""}'
        n = 2
        while code in used:
            code, n = f'{base}{n}{"-" + spec if spec else ""}', n + 1
        used.add(code)
        si = SI_UNITS.get(loinc)
        rows.append({'local_code': code, 'local_name': display[:60].strip(), 'loinc': loinc,
                     'sent_unit': si[0] if si else '', 'factor': f'{si[1]:.6g}' if si else '1', 'dp': si[2] if si else ''})
    return rows


# New codes the lab starts using mid-stream for two existing tests.
RENAMED = {'2339-0': 'GLUC-B2', '6298-4': 'KPOT-B2'}


# ── message builders ─────────────────────────────────────────────────────────

def _pid(rec: Record) -> str:
    ids = v2.comp(rec.mrn, '', '', rec.sender, 'MR')
    if rec.ssn:
        ids += v2.REPEAT + v2.comp(rec.ssn, '', '', 'SSA', 'SS')
    return v2.segment('PID', '1', '', ids, '', v2.comp(rec.family, rec.given, rec.middle), '', rec.dob, rec.gender,
                      '', '', v2.comp(rec.line, '', rec.city, rec.state, rec.postal), '',
                      v2.comp(rec.phone, 'PRN', 'PH') if rec.phone else '', '', '', rec.marital)


def _pv1(visit_no: str, cls: str, provider: str, start: datetime | None, end: datetime | None) -> str:
    code, ptype = CLASS_TO_PV1[cls]
    f = [''] * 46
    f[1], f[2], f[3] = '1', code, v2.comp('', '', '', provider)
    f[18], f[19] = ptype, v2.comp(visit_no, '', '', 'PASREG', 'VN')
    f[39] = v2.escape(provider)
    f[44], f[45] = v2.ts(start), v2.ts(end)
    return v2.segment('PV1', *f[1:])


@dataclass
class Out:
    arrived: datetime
    channel: str
    raw: str
    key: dict


def build(t: Truth) -> tuple[list[Out], dict]:
    recs = _records(t)
    cat = {r['loinc']: r for r in lab_catalogue(t)}
    out: list[Out] = []
    ctl = {s: 0 for s in SENDERS}

    def control(sender: str) -> str:
        ctl[sender] += 1
        return f'{sender[:3]}{ctl[sender]:08d}'

    visit_no = {vid: f'V{_rng("vn", vid).randrange(10**7, 10**8)}' for vid in t.visits}
    # Which registration record each visit was booked under (a duplicate gets used for later visits).
    booked: dict[str, Record] = {}
    for vid, vis in sorted(t.visits.items(), key=lambda kv: kv[1].start):
        rs = recs[('PASREG', vis.patient)]
        booked[vid] = rs[1] if len(rs) > 1 and vis.start >= '2025-09-01' else rs[0]

    # Registration: one ADT per event.
    corrected: set[str] = set()
    for vid, vis in sorted(t.visits.items(), key=lambda kv: kv[1].start):
        rec = booked[vid]
        start, end = _dt(vis.start), _dt(vis.end) if vis.end else None
        r = _rng('adt', vid)
        events = [('A01', start)] if vis.cls == 'IMP' else [('A04', start)]
        if vis.cls in ('IMP', 'EMER'):
            events.append(('A03', end))
        sent_rec = rec
        # A clerk's typo, corrected by an A08 later that day.
        typo = (rec.person not in corrected and r.random() < 0.03 and 'duplicate registration' not in rec.quirks)
        if typo:
            corrected.add(rec.person)
            sent_rec = Record(**{**rec.__dict__, 'given': _typo(rec.given, r), 'quirks': rec.quirks + ['typo corrected by A08']})
        for n_ev, (ev, when) in enumerate(events):
            cid = control('PASREG')
            this_rec = sent_rec if n_ev == 0 else rec
            discharge = when if ev == 'A03' else None
            msg = v2.SEGMENT_END.join([
                v2.msh('PASREG', SENDERS['PASREG'], f'ADT^{ev}^ADT_A01', cid, when),
                v2.segment('EVN', ev, v2.ts(when)),
                _pid(this_rec),
                _pv1(visit_no[vid], vis.cls, vis.provider, start, discharge),
                v2.segment('PV2', '', '', v2.comp(vis.type_code, vis.type_display, 'SCT')),
            ]) + v2.SEGMENT_END
            arrived = when + timedelta(seconds=r.randrange(4, 180))
            out.append(Out(arrived, 'PASREG', msg, {'kind': ev, 'person': rec.person, 'mrn': rec.mrn, 'sender': 'PASREG',
                                                      'visit': vid, 'quirks': list(this_rec.quirks), 'faults': []}))
        if typo:
            cid = control('PASREG')
            when = start + timedelta(hours=r.randrange(2, 8))
            msg = v2.SEGMENT_END.join([
                v2.msh('PASREG', SENDERS['PASREG'], 'ADT^A08^ADT_A01', cid, when),
                v2.segment('EVN', 'A08', v2.ts(when)), _pid(rec),
                _pv1(visit_no[vid], vis.cls, vis.provider, start, end if vis.cls in ('IMP', 'EMER') else None),
            ]) + v2.SEGMENT_END
            out.append(Out(when + timedelta(seconds=30), 'PASREG', msg, {'kind': 'A08', 'person': rec.person, 'mrn': rec.mrn,
                                                                          'sender': 'PASREG', 'visit': vid, 'quirks': ['corrects a typo'], 'faults': []}))

    # Lab results: one ORU per report.
    for rid, rep in sorted(t.reports.items(), key=lambda kv: kv[1].effective):
        rec = recs[('CLINLAB', rep.patient)][0]
        vis = t.visits[rep.visit]
        when = _dt(rep.effective)
        r = _rng('oru', rid)
        cid = control('CLINLAB')
        filler = f'L{_rng("acc", rid).randrange(10**8, 10**9)}'

        def local(loinc: str) -> str:
            if loinc in RENAMED and when >= NEW_CODES_FROM:
                return RENAMED[loinc]
            return cat[loinc]['local_code']

        obr_code = v2.comp(local(rep.loinc), cat[rep.loinc]['local_name'], 'L')
        segs = [v2.msh('CLINLAB', SENDERS['CLINLAB'], 'ORU^R01^ORU_R01', cid, when),
                _pid(rec), _pv1(visit_no[rep.visit], vis.cls, vis.provider, _dt(vis.start), None),
                v2.segment('ORC', 'RE', '', filler),
                v2.segment('OBR', '1', '', filler, obr_code, '', '', v2.ts(when), *([''] * 14), v2.ts(when + timedelta(hours=1)), '', '', 'F')]
        renamed = []
        for i, oid in enumerate(rep.results, 1):
            x = t.results[oid]
            code = local(x.loinc)
            if code != cat[x.loinc]['local_code']:
                renamed.append(code)
            obx3 = v2.comp(code, cat[x.loinc]['local_name'], 'L')
            if x.kind == 'quantity':
                si = SI_UNITS.get(x.loinc)
                if si:
                    unit, factor, dp = si
                    val = f'{x.value / factor:.{dp}f}'
                else:
                    unit, val = x.unit or '', f'{x.value:.2f}'.rstrip('0').rstrip('.')
                obx = v2.segment('OBX', str(i), 'NM', obx3, '', val, v2.comp(unit, unit, 'UCUM'), '', '', '', '', 'F', '', '', v2.ts(when))
            elif x.kind == 'coded':
                obx = v2.segment('OBX', str(i), 'CWE', obx3, '', v2.comp(x.code, x.code_display, 'LN' if x.code_system == 'http://loinc.org' else 'SCT'), '', '', '', '', '', 'F', '', '', v2.ts(when))
            else:
                obx = v2.segment('OBX', str(i), 'ST', obx3, '', v2.escape(x.text), '', '', '', '', '', 'F', '', '', v2.ts(when))
            segs.append(obx)
        msg = v2.SEGMENT_END.join(segs) + v2.SEGMENT_END
        arrived = when + timedelta(hours=1, minutes=r.randrange(5, 60 * 30))
        q = list(rec.quirks) + ([f'unannounced local code {", ".join(sorted(set(renamed)))}'] if renamed else [])
        out.append(Out(arrived, 'CLINLAB', msg, {'kind': 'ORU', 'person': rep.patient, 'mrn': rec.mrn, 'sender': 'CLINLAB',
                                                  'visit': rep.visit, 'report': rid, 'results': rep.results, 'quirks': q, 'faults': []}))

    # Pharmacy: nightly VXU batches.
    for iid, vac in sorted(t.vaccinations.items(), key=lambda kv: kv[1].date):
        rec = recs[('IMMSRX', vac.patient)][0]
        when = _dt(vac.date)
        cid = control('IMMSRX')
        msg = v2.SEGMENT_END.join([
            v2.msh('IMMSRX', SENDERS['IMMSRX'], 'VXU^V04^VXU_V04', cid, when),
            _pid(rec),
            v2.segment('ORC', 'RE', '', f'RX{_rng("rx", iid).randrange(10**7, 10**8)}'),
            v2.segment('RXA', '0', '1', v2.ts(when), v2.ts(when), v2.comp(vac.cvx, vac.display, 'CVX'), '0.5', v2.comp('mL', 'mL', 'UCUM'),
                       *([''] * 12), 'CP'),
        ]) + v2.SEGMENT_END
        batch = (when + timedelta(days=1)).replace(hour=2, minute=0, second=0) + timedelta(seconds=ctl['IMMSRX'] % 600)
        out.append(Out(batch, 'IMMSRX', msg, {'kind': 'VXU', 'person': vac.patient, 'mrn': rec.mrn, 'sender': 'IMMSRX',
                                               'vaccination': iid, 'quirks': list(rec.quirks), 'faults': []}))

    # The registration outage: anything that would have arrived during it arrives in a burst after.
    for o in out:
        if o.channel == 'PASREG' and OUTAGE[0] <= o.arrived < OUTAGE[1]:
            o.arrived = OUTAGE[1] + timedelta(seconds=(o.arrived - OUTAGE[0]).total_seconds() / 60)
            o.key['quirks'].append('delayed by registration outage')

    out = inject_faults(out)
    out.sort(key=lambda o: (o.arrived, o.raw))
    records = {f'{rs[0].sender}|{rec.mrn}': {'person': rec.person, 'quirks': rec.quirks}
               for rs in recs.values() for rec in rs}
    return out, records


# ── fault injection ──────────────────────────────────────────────────────────

FAULTS = {
    'duplicate': 0.03,          # the same message sent again
    'missing_pid': 0.006,       # patient segment lost
    'bad_timestamp': 0.008,     # a date that does not exist
    'bad_header': 0.004,        # junk before MSH / wrong delimiters
    'unsupported_event': 0.012, # an event this interface was never set up for (registration only)
    'empty_result': 0.014,      # a final lab result with no value (lab only)
}


def inject_faults(out: list[Out]) -> list[Out]:
    extra = []
    for o in out:
        r = _rng('fault', o.channel, o.raw)
        roll = r.random()
        acc = 0.0
        for name, p in FAULTS.items():
            acc += p
            if roll < acc:
                if name == 'duplicate':
                    extra.append(Out(o.arrived + timedelta(minutes=r.randrange(1, 240)), o.channel, o.raw,
                                     {**o.key, 'faults': ['duplicate'], 'quirks': list(o.key['quirks'])}))
                elif name == 'missing_pid':
                    o.raw = v2.SEGMENT_END.join(s for s in o.raw.split(v2.SEGMENT_END) if not s.startswith('PID')); o.key['faults'].append(name)
                elif name == 'bad_timestamp':
                    segs = o.raw.split(v2.SEGMENT_END)
                    for i, s in enumerate(segs):
                        if s.startswith(('PV1', 'OBR', 'RXA')):
                            f = s.split('|')
                            pos = {'PV1': 44, 'OBR': 7, 'RXA': 3}[s[:3]]
                            if len(f) > pos and f[pos]:
                                f[pos] = f[pos][:4] + '0231' + f[pos][8:]
                                segs[i] = '|'.join(f)
                                o.key['faults'].append(name)
                            break
                    o.raw = v2.SEGMENT_END.join(segs)
                elif name == 'bad_header':
                    o.raw = '﻿' + o.raw.replace('MSH|^~\\&|', 'MSH|^~\\#|', 1); o.key['faults'].append(name)
                elif name == 'unsupported_event' and o.channel == 'PASREG':
                    o.raw = o.raw.replace('|ADT^A04^ADT_A01|', '|ADT^A31^ADT_A05|', 1).replace('|ADT^A01^ADT_A01|', '|ADT^A31^ADT_A05|', 1)
                    if 'A31' in o.raw:
                        o.key['faults'].append(name)
                elif name == 'empty_result' and o.channel == 'CLINLAB':
                    segs = o.raw.split(v2.SEGMENT_END)
                    for i, s in enumerate(segs):
                        if s.startswith('OBX'):
                            f = s.split('|'); f[5] = ''; segs[i] = '|'.join(f); break
                    o.raw = v2.SEGMENT_END.join(segs); o.key['faults'].append(name)
                break
    return out + extra


def write(t: Truth, feed_dir: Path) -> dict:
    feed_dir.mkdir(parents=True, exist_ok=True)
    out, records = build(t)
    with open(feed_dir / 'feed.ndjson', 'w') as f, open(feed_dir / 'answer_key.ndjson', 'w') as k:
        for seq, o in enumerate(out, 1):
            f.write(json.dumps({'seq': seq, 'arrived': o.arrived.isoformat(), 'channel': o.channel, 'raw': o.raw}) + '\n')
            k.write(json.dumps({'seq': seq, **o.key}) + '\n')
    (feed_dir / 'records_key.json').write_text(json.dumps(records, indent=1))
    with open(feed_dir / 'lab_catalogue.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['local_code', 'local_name', 'sent_unit'])
        w.writeheader()
        for row in lab_catalogue(t):
            w.writerow({k: row[k] for k in ('local_code', 'local_name', 'sent_unit')})
    stats = {'messages': len(out)}
    for o in out:
        stats[o.channel] = stats.get(o.channel, 0) + 1
        for fl in o.key['faults']:
            stats['fault:' + fl] = stats.get('fault:' + fl, 0) + 1
    return stats


def engine_map(t: Truth) -> list[dict]:
    """The interface team's mapping table, written from the lab's catalogue when the feed went live.

    It does not know about codes the lab introduced later (RENAMED): those show up as terminology gaps.
    """
    canon: dict[str, tuple[str, str]] = {}
    for x in t.results.values():
        canon.setdefault(x.loinc, (x.display, x.unit or ''))
    for x in t.reports.values():
        canon.setdefault(x.loinc, (x.display, ''))
    rows = []
    for c in lab_catalogue(t):
        display, unit = canon[c['loinc']]
        rows.append({'local_code': c['local_code'], 'loinc': c['loinc'], 'loinc_display': display,
                     'sent_unit': c['sent_unit'] or unit, 'unit': unit, 'factor': c['factor']})
    return rows
