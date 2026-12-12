"""Look-alike people for stress-testing patient matching.

Synthea's 98 people all have distinct names and birthdays, which makes matching too easy.
Real populations have twins, a father and son with the same name at the same address, and
strangers who share a name and a birthday. These are generated here, not by Synthea, and
are marked as such in the ground truth (Person.note). Each gets copies of two of the original
person's visits, with new ids, shifted dates and the same lab results.
"""
from __future__ import annotations

import copy
import hashlib
import random
import uuid
from datetime import datetime, timedelta

from .truth import Truth, Person

SEED = 'lookalikes-2026'
TWIN_NAMES = {'female': ['Clara', 'Ruth', 'Nora', 'Iris', 'June'], 'male': ['Owen', 'Felix', 'Silas', 'Hugo', 'Arlo']}
STREETS = ['Lantern Way', 'Quarry Rd', 'Willow Bend', 'Harbor View Dr', 'Mill Pond Ln']


def _uid(*parts: str) -> str:
    return str(uuid.UUID(hashlib.md5('|'.join((SEED, *parts)).encode()).hexdigest()))


def _shift(iso: str, days: int) -> str:
    return (datetime.fromisoformat(iso) + timedelta(days=days)).isoformat()


def add(t: Truth, twins: int = 3, juniors: int = 3, namesakes: int = 3) -> list[dict]:
    r = random.Random(SEED)
    adults = [p for p in t.people.values() if '1950' < p.birth_date < '2000' and not p.deceased]
    adults = [p for p in adults if sum(1 for v in t.visits.values() if v.patient == p.id) >= 2]
    picks = r.sample(sorted(adults, key=lambda p: p.id), twins + juniors + namesakes)
    made = []
    for i, base in enumerate(picks):
        kind = 'twin' if i < twins else 'junior' if i < twins + juniors else 'namesake'
        p = copy.deepcopy(base)
        p.id = _uid('person', base.id, kind)
        p.ssn = f'999-{r.randrange(10, 99)}-{r.randrange(1000, 9999)}'
        if kind == 'twin':
            p.given = [r.choice([n for n in TWIN_NAMES[base.gender] if n != base.given[0]])]
        elif kind == 'junior':
            dob = datetime.fromisoformat(base.birth_date)
            p.birth_date = dob.replace(year=min(dob.year + 28, 2004)).date().isoformat()
        else:
            p.line, p.postal = f'{r.randrange(10, 990)} {r.choice(STREETS)}', f'0{r.randrange(1000, 2799)}'
            p.city, p.phone = 'Worcester', f'555-{r.randrange(100, 999)}-{r.randrange(1000, 9999)}'
            p.marital = r.choice(['S', 'M'])
        p.note = f'{kind} of {base.id} (generated look-alike, not from Synthea)'
        t.people[p.id] = p
        base_visits = sorted((v for v in t.visits.values() if v.patient == base.id), key=lambda v: v.start)
        for v in r.sample(base_visits, 2):
            days = r.randrange(3, 40)
            nv = copy.deepcopy(v)
            nv.id, nv.patient = _uid('visit', v.id, p.id), p.id
            nv.start, nv.end = _shift(v.start, days), _shift(v.end, days) if v.end else v.end
            t.visits[nv.id] = nv
            for rep in [x for x in t.reports.values() if x.visit == v.id]:
                nr = copy.deepcopy(rep)
                nr.id, nr.patient, nr.visit, nr.effective = _uid('report', rep.id, p.id), p.id, nv.id, _shift(rep.effective, days)
                nr.results = []
                for oid in rep.results:
                    o = copy.deepcopy(t.results[oid])
                    o.id, o.patient, o.visit, o.effective = _uid('result', oid, p.id), p.id, nv.id, _shift(o.effective, days)
                    t.results[o.id] = o
                    nr.results.append(o.id)
                t.reports[nr.id] = nr
        made.append({'id': p.id, 'kind': kind, 'of': base.id})
    return made
