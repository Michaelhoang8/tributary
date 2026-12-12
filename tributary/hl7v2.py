"""Minimal HL7 v2.5.1 toolkit: escaping, building segments, parsing, timestamps.

Kept small and explicit on purpose: interface work is mostly about knowing exactly
what each field holds, so nothing here hides the wire format.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

FIELD, COMPONENT, REPEAT, ESCAPE, SUB = '|', '^', '~', '\\', '&'
ENCODING = COMPONENT + REPEAT + ESCAPE + SUB
SEGMENT_END = '\r'

_ESC = {'|': '\\F\\', '^': '\\S\\', '~': '\\R\\', '\\': '\\E\\', '&': '\\T\\'}
_UNESC = {v: k for k, v in _ESC.items()}


def escape(value: object) -> str:
    """Escape a value for use inside one component."""
    if value is None:
        return ''
    return ''.join(_ESC.get(ch, ch) for ch in str(value))


def unescape(value: str) -> str:
    return re.sub(r'\\[FSRET]\\', lambda m: _UNESC[m.group(0)], value)


def comp(*parts: object) -> str:
    """Join components, escaping each; trailing empty components are dropped."""
    out = [escape(p) for p in parts]
    while out and out[-1] == '':
        out.pop()
    return COMPONENT.join(out)


def segment(name: str, *fields: str) -> str:
    vals = list(fields)
    while vals and vals[-1] == '':
        vals.pop()
    return FIELD.join([name, *vals])


def msh(sending_app: str, sending_facility: str, msg_type: str, control_id: str, when: datetime,
        receiving_app: str = 'TRIBUTARY', receiving_facility: str = 'HIE') -> str:
    # MSH-1 is the field separator itself and MSH-2 the encoding characters, so they are written raw.
    return FIELD.join(['MSH', ENCODING, sending_app, sending_facility, receiving_app, receiving_facility,
                       ts(when), '', msg_type, control_id, 'P', '2.5.1'])


def ts(when: datetime | None, precision: str = 'second') -> str:
    """HL7 DTM. Times are written in UTC with an explicit +0000 offset."""
    if when is None:
        return ''
    when = when.astimezone(timezone.utc)
    if precision == 'date':
        return when.strftime('%Y%m%d')
    if precision == 'minute':
        return when.strftime('%Y%m%d%H%M') + '+0000'
    return when.strftime('%Y%m%d%H%M%S') + '+0000'


_DTM = re.compile(r'^(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\.\d{1,4})?([+-]\d{4})?$')


def parse_ts(value: str) -> datetime | None:
    """Parse an HL7 DTM. Raises ValueError for anything that is not a real instant."""
    if not value:
        return None
    m = _DTM.match(value)
    if not m:
        raise ValueError(f'not an HL7 timestamp: {value!r}')
    y, mo, d, h, mi, s, _frac, off = m.groups()
    dt = datetime(int(y), int(mo or 1), int(d or 1), int(h or 0), int(mi or 0), int(s or 0))  # ValueError on 20250231
    if off:
        sign = 1 if off[0] == '+' else -1
        from datetime import timedelta
        dt = dt.replace(tzinfo=timezone(sign * timedelta(hours=int(off[1:3]), minutes=int(off[3:5]))))
    else:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def date_precision(value: str) -> str:
    """'date' for YYYYMMDD, otherwise 'datetime' (used to emit FHIR date vs dateTime)."""
    return 'date' if len(value) == 8 else 'datetime'


@dataclass
class Segment:
    name: str
    fields: list[str]  # fields[0] is the segment name; for MSH, fields[1] is the field separator

    def get(self, pos: int, comp_: int | None = None, rep: int = 0) -> str:
        """Field `pos` (1-based, as in the spec), optional component (1-based), repetition (0-based)."""
        if pos >= len(self.fields):
            return ''
        reps = self.fields[pos].split(REPEAT)
        if rep >= len(reps):
            return ''
        val = reps[rep]
        if comp_ is None:
            return unescape(val)
        parts = val.split(COMPONENT)
        return unescape(parts[comp_ - 1]) if comp_ - 1 < len(parts) else ''

    def reps(self, pos: int) -> list[str]:
        if pos >= len(self.fields) or self.fields[pos] == '':
            return []
        return self.fields[pos].split(REPEAT)


@dataclass
class Message:
    raw: str
    segments: list[Segment] = field(default_factory=list)

    def first(self, name: str) -> Segment | None:
        return next((s for s in self.segments if s.name == name), None)

    def all(self, name: str) -> list[Segment]:
        return [s for s in self.segments if s.name == name]

    @property
    def type(self) -> str:
        m = self.first('MSH')
        return f"{m.get(9, 1)}^{m.get(9, 2)}" if m else ''

    @property
    def control_id(self) -> str:
        m = self.first('MSH')
        return m.get(10) if m else ''


class ParseError(ValueError):
    pass


def parse(raw: str) -> Message:
    """Parse one message. Only the standard encoding characters are accepted."""
    if not raw.startswith('MSH'):
        raise ParseError('message does not start with MSH')
    if raw[3:8] != FIELD + ENCODING:
        raise ParseError(f'unexpected delimiters {raw[3:8]!r}; expected |^~\\&')
    segs = []
    for line in re.split(r'\r\n|\r|\n', raw):
        if not line:
            continue
        if not re.match(r'^[A-Z][A-Z0-9]{2}(\||$)', line):
            raise ParseError(f'not a segment: {line[:20]!r}')
        name = line[:3]
        if name == 'MSH':
            parts = ['MSH', FIELD] + line[4:].split(FIELD)
        else:
            parts = line.split(FIELD)
        segs.append(Segment(name, parts))
    return Message(raw, segs)
