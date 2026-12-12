"""Master patient index: decide whether a record from one system is a person we already know.

Every system has its own record numbers, so identity comes from comparing details. Each
agreement or disagreement adds evidence (a Fellegi-Sunter style score). Above LINK the record
joins the existing person. Between REVIEW and LINK it becomes a new person and is put on a
review list for a human, because a wrong merge is worse than a missed one: it puts one
person's results in another's chart.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

import jellyfish

LINK, REVIEW, MARGIN = 10.5, 5.0, 2.5
_NICK = Path(__file__).resolve().parent.parent / 'maps' / 'nicknames.csv'


def _load_nicknames() -> dict[str, str]:
    out = {}
    with open(_NICK) as f:
        for row in csv.DictReader(f):
            out[row['nickname'].upper()] = row['name'].upper()
    return out


NICK = _load_nicknames()


def norm(s: str) -> str:
    return re.sub(r'[^A-Z]', '', (s or '').upper())


def given_key(s: str) -> str:
    n = norm(s)
    return NICK.get(n, n)


@dataclass
class Demo:
    family: str
    given: str
    dob: str       # YYYYMMDD
    gender: str
    ssn: str = ''
    postal: str = ''
    phone: str = ''
    line: str = ''


@dataclass
class Evidence:
    score: float
    parts: list[tuple[str, float]]


def compare(a: Demo, b: Demo) -> Evidence:
    parts: list[tuple[str, float]] = []
    if a.ssn and b.ssn:
        parts.append(('SSN matches', 10.0) if a.ssn == b.ssn else ('SSN differs', -10.0))
    fa, fb = norm(a.family), norm(b.family)
    if fa == fb:
        parts.append(('surname matches', 4.0))
    elif jellyfish.jaro_winkler_similarity(fa, fb) >= 0.9:
        parts.append(('surname nearly matches', 2.5))
    else:
        parts.append(('surname differs', -4.0))
    ga, gb = given_key(a.given), given_key(b.given)
    if ga == gb:
        parts.append(('first name matches' if norm(a.given) == norm(b.given) else 'first name matches as a nickname', 3.0))
    elif jellyfish.jaro_winkler_similarity(ga, gb) >= 0.88:
        parts.append(('first name nearly matches', 1.5))
    elif ga[:1] == gb[:1]:
        parts.append(('first initial matches', 0.5))
    else:
        parts.append(('first name differs', -5.0))   # twins share everything else
    if a.dob == b.dob:
        parts.append(('date of birth matches', 5.0))
    elif len(a.dob) == 8 and len(b.dob) == 8 and a.dob[:4] == b.dob[:4] and a.dob[4:6] == b.dob[6:8] and a.dob[6:8] == b.dob[4:6]:
        parts.append(('date of birth matches with day and month swapped', 2.5))
    elif a.dob[:4] == b.dob[:4]:
        parts.append(('birth year matches, date differs', -2.0))
    else:
        parts.append(('date of birth differs', -6.0))
    if a.gender and b.gender:
        parts.append(('sex matches', 1.0) if a.gender == b.gender else ('sex differs', -4.0))
    if a.postal and b.postal:
        parts.append(('postal code matches', 1.5) if a.postal == b.postal else ('postal code differs', -1.5))
    if a.line and b.line:
        parts.append(('street address matches', 1.5) if norm(a.line) == norm(b.line) else ('street address differs', -1.5))
    if a.phone and b.phone:
        parts.append(('phone matches', 2.0) if re.sub(r'\D', '', a.phone) == re.sub(r'\D', '', b.phone) else ('phone differs', -0.5))
    return Evidence(round(sum(p for _, p in parts), 2), parts)


@dataclass
class Decision:
    eid: str
    how: str                 # 'known record', 'linked', 'new person', 'new person, needs review'
    score: float | None = None
    evidence: list[tuple[str, float]] = field(default_factory=list)
    candidate: str | None = None


class Index:
    def __init__(self) -> None:
        self.xref: dict[tuple[str, str], str] = {}        # (system, record number) -> person id
        self.demos: dict[tuple[str, str], Demo] = {}
        self.members: dict[str, list[tuple[str, str]]] = {}
        self.review: list[dict] = []
        self._n = 0

    def _new(self) -> str:
        self._n += 1
        return f'p{self._n:05d}'

    def composite(self, pid: str) -> Demo:
        """One view of a person: registration's values first, then whatever other systems add."""
        recs = sorted(self.members[pid], key=lambda k: k[0] != 'PASREG')
        out = Demo('', '', '', '')
        for key in recs:
            d = self.demos[key]
            for f in ('family', 'given', 'dob', 'gender', 'ssn', 'postal', 'phone', 'line'):
                if not getattr(out, f) and getattr(d, f):
                    setattr(out, f, getattr(d, f))
        return out

    def resolve(self, system: str, mrn: str, demo: Demo, seq: int) -> Decision:
        key = (system, mrn)
        if key in self.xref:
            self.demos[key] = demo       # this system's latest view of its own record
            return Decision(self.xref[key], 'known record')
        # Compare against everything known about each person, pooled across their records, so a
        # conflicting SSN or phone on one record isn't hidden by a sparser record that happens to agree.
        per = {pid: (ev.score, ev) for pid in self.members for ev in [compare(demo, self.composite(pid))]}
        ranked = sorted(per.items(), key=lambda kv: -kv[1][0])
        best = ranked[0] if ranked else None
        runner = ranked[1] if len(ranked) > 1 else None
        if best and best[1][0] >= LINK and not (runner and runner[1][0] >= LINK and best[1][0] - runner[1][0] < MARGIN):
            eid = best[0]
            dec = Decision(eid, 'linked', best[1][0], best[1][1].parts)
        else:
            eid = self._new()
            dec = Decision(eid, 'new person', best[1][0] if best else None, best[1][1].parts if best else [])
            if best and best[1][0] >= REVIEW:
                ambiguous = best[1][0] >= LINK
                dec.how, dec.candidate = 'new person, needs review', best[0]
                self.review.append({'seq': seq, 'record': f'{system}|{mrn}', 'new_person': eid, 'possible_match': best[0],
                                    'score': best[1][0], 'evidence': best[1][1].parts,
                                    'why': (f'fits {best[0]} and {runner[0]} almost equally well' if ambiguous
                                            else 'close to an existing person, but not close enough to link automatically')})
        self.xref[key] = eid
        self.demos[key] = demo
        self.members.setdefault(eid, []).append(key)
        return dec
