"""Ground truth: the Synthea records the simulated hospital systems report on.

Only what the feed can carry is kept: who the patient is, their visits, lab results and
vaccinations from WINDOW_START on. The engine never reads this; the scorer compares
against it.
"""
from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass, field, asdict
from pathlib import Path

WINDOW_START = '2024-12-01'


def _clean(name: str) -> str:
    """Synthea appends digits to names to keep them unique (Abby752). Real people don't have those."""
    return re.sub(r'\d+', '', name).strip()


@dataclass
class Person:
    id: str
    family: str
    given: list[str]
    prefix: str
    gender: str
    birth_date: str
    ssn: str
    line: str
    city: str
    state: str
    postal: str
    phone: str
    marital: str
    deceased: str | None
    note: str = ''          # set on generated look-alikes


@dataclass
class Visit:
    id: str
    patient: str
    cls: str            # AMB, EMER, IMP, HH, VR
    type_code: str      # SNOMED
    type_display: str
    start: str
    end: str
    provider: str       # serviceProvider display


@dataclass
class LabResult:
    id: str
    patient: str
    visit: str
    loinc: str
    display: str
    effective: str
    kind: str                     # 'quantity', 'coded' or 'text'
    value: float | None = None
    unit: str | None = None
    code: str | None = None       # coded result: SNOMED code
    code_display: str | None = None
    code_system: str | None = None  # coded result: usually SNOMED CT, sometimes a LOINC answer code
    text: str | None = None


@dataclass
class LabReport:
    id: str            # DiagnosticReport id, or the Observation id for a result reported on its own
    patient: str
    visit: str
    loinc: str
    display: str
    effective: str
    results: list[str] = field(default_factory=list)


@dataclass
class Vaccination:
    id: str
    patient: str
    visit: str
    cvx: str
    display: str
    date: str


@dataclass
class Truth:
    people: dict[str, Person] = field(default_factory=dict)
    visits: dict[str, Visit] = field(default_factory=dict)
    results: dict[str, LabResult] = field(default_factory=dict)
    reports: dict[str, LabReport] = field(default_factory=dict)
    vaccinations: dict[str, Vaccination] = field(default_factory=dict)

    def to_json(self) -> dict:
        return {k: {i: asdict(v) for i, v in getattr(self, k).items()} for k in ('people', 'visits', 'results', 'reports', 'vaccinations')}


def _ref(r: dict, key: str) -> str:
    return (r.get(key) or {}).get('reference', '').replace('urn:uuid:', '')


def _cat(r: dict) -> str:
    return ((r.get('category') or [{}])[0].get('coding') or [{}])[0].get('code', '')


def load(zip_path: Path) -> Truth:
    t = Truth()
    with zipfile.ZipFile(zip_path) as z:
        names = sorted(n for n in z.namelist() if n.endswith('.json') and re.search(r'_[0-9a-f]{8}-', n))
        for n in names:
            _load_bundle(t, json.loads(z.read(n)))
    # Keep only people the feed will actually mention.
    seen = {v.patient for v in t.visits.values()}
    t.people = {k: v for k, v in t.people.items() if k in seen}
    return t


def _load_bundle(t: Truth, bundle: dict) -> None:
    rs = [e['resource'] for e in bundle.get('entry', [])]
    p = next(r for r in rs if r['resourceType'] == 'Patient')
    off = next((n for n in p.get('name', []) if n.get('use') == 'official'), p['name'][0])
    addr = (p.get('address') or [{}])[0]
    ssn = next((i['value'] for i in p.get('identifier', []) if i.get('system') == 'http://hl7.org/fhir/sid/us-ssn'), '')
    phone = next((x['value'] for x in p.get('telecom', []) if x.get('system') == 'phone'), '')
    t.people[p['id']] = Person(
        id=p['id'], family=_clean(off['family']), given=[_clean(g) for g in off.get('given', [])],
        prefix=(off.get('prefix') or [''])[0], gender=p.get('gender', 'unknown'), birth_date=p['birthDate'],
        ssn=ssn, line=(addr.get('line') or [''])[0], city=addr.get('city', ''), state=addr.get('state', ''),
        postal=addr.get('postalCode', ''), phone=phone,
        marital=((p.get('maritalStatus') or {}).get('coding') or [{}])[0].get('code', ''),
        deceased=p.get('deceasedDateTime'))

    in_window = lambda d: bool(d) and d >= WINDOW_START  # noqa: E731
    for r in rs:
        if r['resourceType'] == 'Encounter' and in_window(r['period']['start']):
            ty = r['type'][0]['coding'][0]
            t.visits[r['id']] = Visit(r['id'], p['id'], r['class']['code'], ty['code'], ty.get('display', ''),
                                      r['period']['start'], r['period'].get('end', ''),
                                      (r.get('serviceProvider') or {}).get('display', ''))
    obs = {r['id']: r for r in rs if r['resourceType'] == 'Observation' and _cat(r) == 'laboratory'
           and in_window(r.get('effectiveDateTime')) and _ref(r, 'encounter') in t.visits}
    for oid, r in obs.items():
        c = r['code']['coding'][0]
        lr = LabResult(oid, p['id'], _ref(r, 'encounter'), c['code'], c.get('display', ''), r['effectiveDateTime'], 'text')
        if 'valueQuantity' in r:
            lr.kind, lr.value, lr.unit = 'quantity', float(r['valueQuantity']['value']), r['valueQuantity'].get('unit')
        elif 'valueCodeableConcept' in r:
            cc = r['valueCodeableConcept']['coding'][0]
            lr.kind, lr.code, lr.code_display, lr.code_system = 'coded', cc['code'], cc.get('display', ''), cc.get('system')
        else:
            lr.text = r.get('valueString', '')
        t.results[oid] = lr
    grouped: set[str] = set()
    for r in rs:
        if r['resourceType'] == 'DiagnosticReport' and _cat(r) == 'LAB' and in_window(r.get('effectiveDateTime')):
            members = [x['reference'].replace('urn:uuid:', '') for x in r.get('result', [])]
            members = [m for m in members if m in obs]
            if not members:
                continue
            c = r['code']['coding'][0]
            t.reports[r['id']] = LabReport(r['id'], p['id'], _ref(r, 'encounter'), c['code'], c.get('display', ''),
                                           r['effectiveDateTime'], members)
            grouped.update(members)
    for oid in obs:
        lr = t.results[oid]
        if oid not in grouped:  # a result ordered on its own (e.g. eGFR) is its own report
            t.reports[oid] = LabReport(oid, lr.patient, lr.visit, lr.loinc, lr.display, lr.effective, [oid])
    for r in rs:
        if r['resourceType'] == 'Immunization' and in_window(r.get('occurrenceDateTime')) and _ref(r, 'encounter') in t.visits:
            c = r['vaccineCode']['coding'][0]
            t.vaccinations[r['id']] = Vaccination(r['id'], p['id'], _ref(r, 'encounter'), c['code'], c.get('display', ''),
                                                  r['occurrenceDateTime'])
