"""FHIR R4 resources built from accepted messages, with a field-level trace of where each value came from."""
from __future__ import annotations

from datetime import datetime

from .. import hl7v2 as v2

BASE = 'https://tributary.example'
SYS_MRN = {'PASREG': f'{BASE}/id/northgate-mrn', 'CLINLAB': f'{BASE}/id/meridian-lab-mrn', 'IMMSRX': f'{BASE}/id/harbour-rx-mrn'}
SYS_VISIT = f'{BASE}/id/northgate-visit'
SYS_LOCAL_LAB = f'{BASE}/CodeSystem/meridian-lab-codes'
SYS_FILLER = f'{BASE}/id/meridian-accession'
SYS_RX = f'{BASE}/id/harbour-rx-order'
LOINC, SNOMED, UCUM, CVX = 'http://loinc.org', 'http://snomed.info/sct', 'http://unitsofmeasure.org', 'http://hl7.org/fhir/sid/cvx'
ACT = 'http://terminology.hl7.org/CodeSystem/v3-ActCode'
GENDER = {'F': 'female', 'M': 'male', 'O': 'other', 'U': 'unknown', 'A': 'other', 'N': 'unknown', '': 'unknown'}
CLASS = {'O': ('AMB', 'ambulatory'), 'E': ('EMER', 'emergency'), 'I': ('IMP', 'inpatient encounter'),
         'P': ('PRENC', 'pre-admission'), 'R': ('AMB', 'ambulatory'), 'B': ('AMB', 'ambulatory')}
PTYPE = {'HH': ('HH', 'home health'), 'VR': ('VR', 'virtual')}
MARITAL = {'S': 'Never Married', 'M': 'Married', 'D': 'Divorced', 'W': 'Widowed', 'A': 'Annulled', 'L': 'Legally Separated'}
TAGS = f'{BASE}/CodeSystem/engine-tags'
# HL7 table 0396 coding-system names as sent in CWE.3
CODING = {'SCT': 'http://snomed.info/sct', 'LN': 'http://loinc.org', 'UCUM': 'http://unitsofmeasure.org', 'CVX': 'http://hl7.org/fhir/sid/cvx'}
CODING_NAME = {'SCT': 'SNOMED CT', 'LN': 'LOINC answer', 'UCUM': 'UCUM', 'CVX': 'CVX'}


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def date_iso(yyyymmdd: str) -> str:
    return f'{yyyymmdd[:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}'


def title(s: str) -> str:
    """Upper-case-only systems: 'MULLER' -> 'Muller', keeping O'Neil / Smith-Jones shapes."""
    if not s or not s.isupper():
        return s
    out, cap = [], True
    for ch in s.lower():
        out.append(ch.upper() if cap else ch)
        cap = not ch.isalpha()
    return ''.join(out)


def _x(s: object) -> str:
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def narrative(r: dict) -> dict:
    """A short human-readable summary, as FHIR asks every resource to carry (dom-6)."""
    t = r['resourceType']
    if t == 'Patient':
        n = r['name'][0]
        body = f"{' '.join(n.get('given', []))} {n.get('family', '')}, {r.get('gender', '')}, born {r.get('birthDate', '')}"
    elif t == 'Encounter':
        ty = ((r.get('type') or [{}])[0].get('coding') or [{}])[0].get('display', '')
        body = f"{r['class'].get('display', r['class']['code'])} visit {ty} from {r.get('period', {}).get('start', '?')}".replace('  ', ' ')
    elif t == 'Observation':
        q = r.get('valueQuantity')
        val = f"{q['value']:g} {q.get('unit', '')}" if q else (r.get('valueCodeableConcept') or {}).get('text') or r.get('valueString', '')
        body = f"{r['code'].get('text', '')}: {val} ({r.get('effectiveDateTime', '')})"
    elif t == 'DiagnosticReport':
        body = f"{r['code'].get('text', '')}, {len(r.get('result', []))} results ({r.get('effectiveDateTime', '')})"
    else:
        body = f"{r['vaccineCode'].get('text', '')} on {r.get('occurrenceDateTime', '')}"
    return {'status': 'generated', 'div': f'<div xmlns="http://www.w3.org/1999/xhtml">{_x(body)}</div>'}


class Store:
    def __init__(self, lab_map: dict[str, dict]):
        self.lab_map = lab_map
        self.patients: dict[str, dict] = {}       # pid -> {'fields': {name: (rank, arrived, value, source)}, 'ids': set}
        self.encounters: dict[str, dict] = {}
        self.observations: dict[str, dict] = {}
        self.reports: dict[str, dict] = {}
        self.immunizations: dict[str, dict] = {}
        self.gaps: dict[str, dict] = {}

    # ── people ────────────────────────────────────────────────────────────
    def patient(self, pid: str, system: str, mrn: str, d: dict, rank: int, arrived: datetime) -> None:
        p = self.patients.setdefault(pid, {'fields': {}, 'ids': {}, 'order': {}})
        p['ids'][(system, mrn)] = True
        order = p['order'].setdefault((system, mrn), len(p['order']))   # 0 for the first record we saw
        if d.get('ssn'):
            p['ids'][('SSA', d['ssn'])] = True
        for k, val in d.items():
            if not val or k == 'ssn':
                continue
            cur = p['fields'].get(k)
            # Survivorship: the highest-ranked system wins. When one system has two records for this person
            # (a duplicate registration), the record it created first wins: the newer one is the error.
            # Within one record the latest message wins, so an A08 corrects a typo.
            mine = (rank, -order, arrived)
            if cur is None or mine >= cur[0]:
                p['fields'][k] = (mine, arrived, val, system)

    def duplicates(self) -> list[dict]:
        """People with two records in the same system: a merge request for that system's registration team."""
        out = []
        for pid, p in sorted(self.patients.items()):
            by_sys: dict[str, list[str]] = {}
            for (system, mrn) in p['order']:
                by_sys.setdefault(system, []).append(mrn)
            for system, mrns in by_sys.items():
                if len(mrns) > 1:
                    out.append({'patient': pid, 'system': system, 'keep': mrns[0], 'merge': mrns[1:]})
        return out

    def _patient_resource(self, pid: str) -> dict:
        p = self.patients[pid]
        f = {k: v[2] for k, v in p['fields'].items()}
        ids = []
        for (system, value) in p['ids']:
            if system == 'SSA':
                # 'SS' is in HL7 v2 table 0203 but not in FHIR R4's identifier-type value set; the system URI says it all.
                ids.append({'system': 'http://hl7.org/fhir/sid/us-ssn', 'value': value})
            else:
                ids.append({'type': {'coding': [{'system': 'http://terminology.hl7.org/CodeSystem/v2-0203', 'code': 'MR'}]},
                            'system': SYS_MRN.get(system, f'{BASE}/id/{system.lower()}'), 'value': value})
        given = [g for g in (title(f.get('given', '')), title(f.get('middle', ''))) if g]
        r = {'resourceType': 'Patient', 'id': pid, 'identifier': ids,
             'name': [{'use': 'official', 'family': title(f.get('family', '')), 'given': given}],
             'gender': GENDER.get(f.get('gender', ''), 'unknown'), 'birthDate': date_iso(f['dob'])}
        if f.get('phone'):
            r['telecom'] = [{'system': 'phone', 'value': f['phone'], 'use': 'home'}]
        if f.get('line') or f.get('postal'):
            a = {'line': [f['line']] if f.get('line') else None, 'city': f.get('city') or None, 'state': f.get('state') or None,
                 'postalCode': f.get('postal') or None, 'country': 'US'}
            r['address'] = [{k: v for k, v in a.items() if v}]
        if f.get('marital') in MARITAL:
            r['maritalStatus'] = {'coding': [{'system': 'http://terminology.hl7.org/CodeSystem/v3-MaritalStatus',
                                              'code': f['marital'], 'display': MARITAL[f['marital']]}]}
        return r

    # ── messages ─────────────────────────────────────────────────────────
    def apply(self, msg: v2.Message, pid: str, seq: int) -> tuple[list[str], list[list[str]], list[dict]]:
        t = msg.type
        lineage: list[list[str]] = [['PID-3', msg.first('PID').get(3, 1), 'Patient.identifier (via patient matching)'],
                                    ['PID-5.1', msg.first('PID').get(5, 1), 'Patient.name.family'],
                                    ['PID-7', msg.first('PID').get(7), 'Patient.birthDate']]
        warnings: list[dict] = []
        created: list[str] = [f'Patient/{pid}']
        if t.startswith('ADT'):
            created += self._encounter(msg, pid, t.split('^')[1], lineage)
        elif t == 'ORU^R01':
            created += self._encounter(msg, pid, None, lineage)
            created += self._results(msg, pid, seq, lineage, warnings)
        elif t == 'VXU^V04':
            created += self._vaccination(msg, pid, lineage)
        return created, lineage, warnings

    def _encounter(self, msg: v2.Message, pid: str, event: str | None, lineage: list) -> list[str]:
        pv1 = msg.first('PV1')
        visit = pv1.get(19, 1)
        eid = f'e-{visit.lower()}'
        e = self.encounters.get(eid)
        ptype = pv1.get(18)
        cls = PTYPE.get(ptype) or CLASS.get(pv1.get(2), ('AMB', 'ambulatory'))
        if e is None:
            e = self.encounters[eid] = {'resourceType': 'Encounter', 'id': eid, 'status': 'unknown',
                                        'identifier': [{'system': SYS_VISIT, 'value': visit}],
                                        'class': {'system': ACT, 'code': cls[0], 'display': cls[1]},
                                        'subject': {'reference': f'Patient/{pid}'}, '_from_adt': False}
        if event is None and e['_from_adt']:
            return [f'Encounter/{eid}']          # a lab message only references the visit; registration owns it
        start, end = v2.parse_ts(pv1.get(44)), v2.parse_ts(pv1.get(45)) if pv1.get(45) else None
        e['class'] = {'system': ACT, 'code': cls[0], 'display': cls[1]}
        e['subject'] = {'reference': f'Patient/{pid}'}
        period = e.get('period', {})
        if start:
            period['start'] = iso(start)
        if end:
            period['end'] = iso(end)
        if period:
            e['period'] = period
        if pv1.get(39):
            e['serviceProvider'] = {'display': pv1.get(39)}
        if event:
            e['_from_adt'] = True
            e['status'] = {'A01': 'in-progress', 'A04': 'arrived', 'A03': 'finished'}.get(event, e['status'])
            pv2 = msg.first('PV2')
            if pv2 and pv2.get(3, 1):
                e['type'] = [{'coding': [{'system': SNOMED, 'code': pv2.get(3, 1), 'display': pv2.get(3, 2)}]}]
                lineage.append(['PV2-3', pv2.get(3, 1), 'Encounter.type (SNOMED CT)'])
        lineage += [['PV1-19', visit, 'Encounter.identifier'], ['PV1-2' + (' / PV1-18' if ptype else ''), pv1.get(2) + (f' / {ptype}' if ptype else ''), f'Encounter.class = {cls[0]}'],
                    ['PV1-44', pv1.get(44), 'Encounter.period.start']]
        if end:
            lineage.append(['PV1-45', pv1.get(45), 'Encounter.period.end'])
        return [f'Encounter/{eid}']

    def _code(self, local: str, local_name: str, warnings: list, seq: int, where: str) -> tuple[dict, dict | None]:
        m = self.lab_map.get(local)
        local_coding = {'system': SYS_LOCAL_LAB, 'code': local, 'display': local_name}
        if not m:
            g = self.gaps.setdefault(local, {'local_code': local, 'local_name': local_name, 'first_seen': seq, 'count': 0})
            g['count'] += 1
            warnings.append({'code': 'UNMAPPED_CODE', 'text': f'{where} local code {local} has no LOINC mapping; kept as the local code'})
            return {'coding': [local_coding], 'text': local_name}, None
        return {'coding': [{'system': LOINC, 'code': m['loinc'], 'display': m['loinc_display']}, local_coding], 'text': m['loinc_display']}, m

    def _results(self, msg: v2.Message, pid: str, seq: int, lineage: list, warnings: list) -> list[str]:
        obr = msg.first('OBR')
        pv1 = msg.first('PV1')
        filler = obr.get(3)
        enc = {'reference': f'Encounter/e-{pv1.get(19, 1).lower()}'}
        code, _ = self._code(obr.get(4, 1), obr.get(4, 2), warnings, seq, 'OBR-4')
        collected = v2.parse_ts(obr.get(7))
        rid = f'r-{filler.lower()}'
        performer = [{'display': msg.first('MSH').get(4)}] if msg.first('MSH').get(4) else None
        results, created = [], []
        for o in msg.all('OBX'):
            oid = f'o-{filler.lower()}-{o.get(1)}'
            ocode, m = self._code(o.get(3, 1), o.get(3, 2), warnings, seq, f'OBX {o.get(1)}')
            when = v2.parse_ts(o.get(14)) or collected
            r = {'resourceType': 'Observation', 'id': oid, 'identifier': [{'system': SYS_FILLER, 'value': f'{filler}-{o.get(1)}'}],
                 'status': {'F': 'final', 'C': 'corrected', 'P': 'preliminary'}.get(o.get(11), 'unknown'),
                 'category': [{'coding': [{'system': 'http://terminology.hl7.org/CodeSystem/observation-category', 'code': 'laboratory'}]}],
                 'code': ocode, 'subject': {'reference': f'Patient/{pid}'}, 'encounter': enc, 'effectiveDateTime': iso(when),
                 'performer': performer}
            if m is None:
                r['meta'] = {'tag': [{'system': TAGS, 'code': 'unmapped-local-code', 'display': 'Local code with no LOINC mapping'}]}
            kind = o.get(2)
            if kind == 'NM':
                value, unit = float(o.get(5)), o.get(6, 1)
                note = f'{o.get(5)} {unit}'
                if m and m['unit'] and unit == m['sent_unit'] and m['sent_unit'] != m['unit']:
                    value, unit = round(value * float(m['factor']), 4), m['unit']
                    note += f' → {value:g} {unit} (× {float(m["factor"]):g})'
                elif m and m['unit'] and unit != m['unit']:
                    warnings.append({'code': 'UNEXPECTED_UNIT', 'text': f'OBX {o.get(1)} unit {unit!r}; expected {m["unit"]!r}'})
                r['valueQuantity'] = {'value': value, 'unit': unit, 'system': UCUM, 'code': unit}
                if len(lineage) < 30:
                    lineage.append([f'OBX-{o.get(1)}.5', note, 'Observation.valueQuantity'])
            elif kind == 'CWE':
                r['valueCodeableConcept'] = {'coding': [{'system': CODING.get(o.get(5, 3), SNOMED), 'code': o.get(5, 1), 'display': o.get(5, 2)}], 'text': o.get(5, 2)}
                if len(lineage) < 30:
                    lineage.append([f'OBX-{o.get(1)}.5', f'{o.get(5, 1)} {o.get(5, 2)}', f'Observation.valueCodeableConcept ({CODING_NAME.get(o.get(5, 3), o.get(5, 3))})'])
            else:
                r['valueString'] = o.get(5)
            if len(lineage) < 30:
                lineage.append([f'OBX-{o.get(1)}.3', o.get(3, 1), f'Observation.code = {ocode["coding"][0]["code"]}' + ('' if m else ' (unmapped)')])
            self.observations[oid] = r
            results.append({'reference': f'Observation/{oid}'})
            created.append(f'Observation/{oid}')
        self.reports[rid] = {'resourceType': 'DiagnosticReport', 'id': rid, 'identifier': [{'system': SYS_FILLER, 'value': filler}],
                             'status': 'final' if obr.get(25) == 'F' else 'partial',
                             'category': [{'coding': [{'system': 'http://terminology.hl7.org/CodeSystem/v2-0074', 'code': 'LAB'}]}],
                             'code': code, 'subject': {'reference': f'Patient/{pid}'}, 'encounter': enc,
                             'effectiveDateTime': iso(collected), 'performer': performer, 'issued': iso(v2.parse_ts(obr.get(22))) if obr.get(22) else None,
                             'result': results}
        lineage[3:3] = [['OBR-3', filler, 'DiagnosticReport.identifier'], ['OBR-4', obr.get(4, 1), f'DiagnosticReport.code = {code["coding"][0]["code"]}'],
                        ['OBR-7', obr.get(7), 'DiagnosticReport.effectiveDateTime']]
        return [f'DiagnosticReport/{rid}'] + created

    def _vaccination(self, msg: v2.Message, pid: str, lineage: list) -> list[str]:
        rxa, orc = msg.first('RXA'), msg.first('ORC')
        order = orc.get(3) if orc else f'{msg.control_id}'
        iid = f'i-{order.lower()}'
        when = v2.parse_ts(rxa.get(3))
        r = {'resourceType': 'Immunization', 'id': iid, 'identifier': [{'system': SYS_RX, 'value': order}],
             'status': 'completed' if rxa.get(20) in ('CP', '') else 'not-done',
             'vaccineCode': {'coding': [{'system': CVX, 'code': rxa.get(5, 1), 'display': rxa.get(5, 2)}], 'text': rxa.get(5, 2)},
             'patient': {'reference': f'Patient/{pid}'}, 'occurrenceDateTime': iso(when), 'primarySource': True}
        if rxa.get(6) and rxa.get(6) != '999':
            r['doseQuantity'] = {'value': float(rxa.get(6)), 'unit': rxa.get(7, 1), 'system': UCUM, 'code': rxa.get(7, 1)}
        self.immunizations[iid] = r
        lineage += [['ORC-3', order, 'Immunization.identifier'], ['RXA-5', f'{rxa.get(5, 1)} {rxa.get(5, 2)}', 'Immunization.vaccineCode (CVX)'],
                    ['RXA-3', rxa.get(3), 'Immunization.occurrenceDateTime'], ['RXA-6/7', f'{rxa.get(6)} {rxa.get(7, 1)}', 'Immunization.doseQuantity']]
        return [f'Immunization/{iid}']

    # ── output ───────────────────────────────────────────────────────────
    def export(self) -> dict[str, list[dict]]:
        def clean(r: dict) -> dict:
            out = {k: v for k, v in r.items() if not k.startswith('_') and v is not None}
            text = narrative(out)
            return {'resourceType': out.pop('resourceType'), 'id': out.pop('id'), 'text': text, **out}
        return {
            'Patient': [clean(self._patient_resource(p)) for p in sorted(self.patients)],
            'Encounter': [clean(e) for _, e in sorted(self.encounters.items())],
            'DiagnosticReport': [clean(r) for _, r in sorted(self.reports.items())],
            'Observation': [clean(o) for _, o in sorted(self.observations.items())],
            'Immunization': [clean(i) for _, i in sorted(self.immunizations.items())],
        }

    @staticmethod
    def validate(resources: dict[str, list[dict]]) -> dict:
        """Check every resource against the FHIR R4 (4.0.1) models in fhir.resources."""
        from fhir.resources import construct_fhir_element
        bad, checked = [], 0
        for rtype, items in resources.items():
            for r in items:
                checked += 1
                try:
                    construct_fhir_element(rtype, r)
                except Exception as e:  # pydantic ValidationError
                    bad.append({'resource': f'{rtype}/{r.get("id")}', 'error': str(e).splitlines()[:6]})
        return {'checked': checked, 'invalid': len(bad), 'errors': bad[:50], 'validator': 'fhir.resources 6.4.0 (FHIR R4 4.0.1 models)'}
