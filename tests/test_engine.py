import json
from datetime import datetime, timezone

import pytest

from tributary import hl7v2 as v2
from tributary.engine import mpi
from tributary.engine.fhir import Store, title
from tributary.engine.pipeline import check, demographics, load_lab_map, run

T = datetime(2025, 3, 4, 10, 30, tzinfo=timezone.utc)


def adt(event='A04', pid=None, pv1_44='20250304103000+0000', control='PAS1'):
    pid = pid or 'PID|1||N1234567^^^PASREG^MR~999-11-2222^^^SSA^SS||Muller^Abby^Victor||19990426|F|||652 Morar Rest^^Boston^MA^02131||555-905-6417^PRN^PH|||S'
    pv1 = 'PV1|1|O|^^^CLINIC' + '|' * 16 + 'V100^^^PASREG^VN' + '|' * 25 + pv1_44
    return '\r'.join([v2.msh('PASREG', 'NORTHGATE HEALTH', f'ADT^{event}^ADT_A01', control, T), f'EVN|{event}', pid, pv1,
                      'PV2|||162673000^General examination of patient (procedure)^SCT']) + '\r'


def oru(obx, code='GB-B', control='CLI1'):
    return '\r'.join([v2.msh('CLINLAB', 'MERIDIAN REFERENCE LAB', 'ORU^R01^ORU_R01', control, T),
                      'PID|1||ML100^^^CLINLAB^MR||MULLER^ABBY||19990426|F|||^^^^02131',
                      'PV1|1|O|' + '|' * 16 + 'V100^^^PASREG^VN' + '|' * 25 + '20250304103000+0000',
                      'ORC|RE||L1', f'OBR|1||L1|{code}^Glucose^L|||20250304103000+0000' + '|' * 15 + '20250304113000+0000|||F', obx]) + '\r'


# ── the wire format ─────────────────────────────────────────────────────

def test_escaping_round_trips():
    raw = 'A|B^C~D\\E&F'
    assert v2.unescape(v2.escape(raw)) == raw
    seg = v2.parse(v2.msh('X', 'Y', 'ADT^A04', '1', T) + '\rNTE|1||' + v2.escape(raw)).first('NTE')
    assert seg.get(3) == raw


def test_msh_field_numbers_follow_the_spec():
    m = v2.parse(adt())
    assert m.first('MSH').get(3) == 'PASREG' and m.type == 'ADT^A04' and m.control_id == 'PAS1'


def test_impossible_dates_are_rejected():
    with pytest.raises(ValueError):
        v2.parse_ts('20250231103000+0000')
    assert v2.parse_ts('20250304103000+0000') == T


def test_wrong_delimiters_are_unreadable():
    with pytest.raises(v2.ParseError):
        v2.parse(adt().replace('|^~\\&|', '|^~\\#|', 1))


# ── checking messages ───────────────────────────────────────────────────

def codes(raw):
    return [c for c, _ in check(v2.parse(raw))]


def test_a_clean_message_passes():
    assert codes(adt()) == []


def test_missing_pid_is_rejected():
    raw = '\r'.join(s for s in adt().split('\r') if not s.startswith('PID'))
    assert codes(raw) == ['MISSING_PID']


def test_bad_admit_time_is_rejected():
    assert 'BAD_TIMESTAMP' in codes(adt(pv1_44='20250231103000+0000'))


def test_final_result_without_value_is_rejected():
    assert 'EMPTY_RESULT' in codes(oru('OBX|1|NM|GB-B^Glucose^L||||||||F|||20250304103000+0000'))


# ── patient matching ────────────────────────────────────────────────────

def D(**kw):
    base = dict(family='Muller', given='Abby', dob='19990426', gender='F')
    return mpi.Demo(**{**base, **kw})


def test_nickname_and_case_still_match():
    assert mpi.compare(D(family='MULLER', given='ABIGAIL'), D()).score >= mpi.LINK


def test_swapped_day_and_month_counts_for_less_but_can_still_link():
    ev = mpi.compare(D(dob='19990604', postal='02131'), D(dob='19990406', postal='02131'))
    assert any('swapped' in p for p, _ in ev.parts) and ev.score >= mpi.LINK


def test_twins_are_not_merged():
    twin = mpi.compare(D(given='Clara', postal='02131', phone='555', line='1 Elm'), D(postal='02131', phone='555', line='1 Elm'))
    assert twin.score < mpi.LINK


def test_different_ssn_wins_over_everything_else():
    assert mpi.compare(D(ssn='999-11-1111', postal='1'), D(ssn='999-22-2222', postal='1')).score < mpi.REVIEW


def test_same_name_and_birthday_elsewhere_goes_to_review_not_a_link():
    idx = mpi.Index()
    idx.resolve('PASREG', 'N1', D(postal='02131', line='1 Elm St', phone='555-1'), 1)
    d = idx.resolve('PASREG', 'N2', D(postal='01999', line='7 Quarry Rd', phone='555-2'), 2)
    assert d.how == 'new person, needs review' and idx.review


def test_known_record_numbers_skip_matching():
    idx = mpi.Index()
    a = idx.resolve('CLINLAB', 'ML1', D(), 1)
    assert idx.resolve('CLINLAB', 'ML1', D(family='Changed'), 2).eid == a.eid


# ── building FHIR ───────────────────────────────────────────────────────

def test_upper_case_names_are_title_cased():
    assert title('MULLER') == 'Muller' and title("O'NEIL-SMITH") == "O'Neil-Smith" and title('McKay') == 'McKay'


def test_si_units_are_converted_to_match_the_loinc_code():
    store = Store(load_lab_map())
    msg = v2.parse(oru('OBX|1|NM|GB-B^Glucose^L||5.5|mmol/L^mmol/L^UCUM|||||F|||20250304103000+0000'))
    store.apply(msg, 'p1', 1)
    obs = next(iter(store.observations.values()))
    assert obs['code']['coding'][0]['code'] == '2339-0'
    assert obs['valueQuantity'] == {'value': pytest.approx(99.088), 'unit': 'mg/dL', 'system': 'http://unitsofmeasure.org', 'code': 'mg/dL'}


def test_unknown_local_codes_are_kept_and_flagged():
    store = Store(load_lab_map())
    _, _, warnings = store.apply(v2.parse(oru('OBX|1|NM|NEW-1^New test^L||1|mg/dL^mg/dL^UCUM|||||F', code='NEW-1')), 'p1', 1)
    obs = next(iter(store.observations.values()))
    assert obs['code']['coding'][0]['code'] == 'NEW-1' and obs['meta']['tag'][0]['code'] == 'unmapped-local-code'
    assert any(w['code'] == 'UNMAPPED_CODE' for w in warnings) and 'NEW-1' in store.gaps


def test_a08_corrects_a_typo_but_a_duplicate_registration_does_not_overwrite():
    store = Store({})
    t0, t1, t2 = T, T.replace(hour=12), T.replace(hour=14)
    base = demographics(v2.parse(adt()).first('PID'))[3]
    store.patient('p1', 'PASREG', 'N1', {**base, 'given': 'Abyb'}, 3, t0)
    store.patient('p1', 'PASREG', 'N1', base, 3, t1)                       # A08 on the same record
    store.patient('p1', 'PASREG', 'N2', {**base, 'family': 'Mulelr'}, 3, t2)  # a second, newer record
    name = store._patient_resource('p1')['name'][0]
    assert name['given'][0] == 'Abby' and name['family'] == 'Muller'
    assert store.duplicates() == [{'patient': 'p1', 'system': 'PASREG', 'keep': 'N1', 'merge': ['N2']}]


# ── the whole engine ────────────────────────────────────────────────────

def test_end_to_end_small_feed(tmp_path):
    msgs = [adt(), adt(), oru('OBX|1|NM|GB-B^Glucose^L||5.5|mmol/L^mmol/L^UCUM|||||F|||20250304103000+0000'),
            '﻿' + adt(control='PAS9').replace('|^~\\&|', '|^~\\#|', 1)]
    feed = tmp_path / 'feed.ndjson'
    feed.write_text(''.join(json.dumps({'seq': i, 'arrived': T.isoformat(), 'channel': 'X', 'raw': m}) + '\n' for i, m in enumerate(msgs, 1)))
    s = run(feed, tmp_path / 'out')
    assert (s['accepted'], s['duplicate'], s['rejected']) == (2, 1, 1)
    assert s['people'] == 1 and s['fhir_invalid'] == 0
    assert s['resources']['Observation'] == 1 and s['resources']['Encounter'] == 1
