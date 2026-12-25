// Reads an HL7 v2 message, says what's in it in plain words, and makes a copy without the person in it.
// What each field is: [position, what people call it, kind]. The kind decides what happens to it in the copy.
export const FIELDS = {
  MSH: ['What this message is', [3, 'Sent by', 'keep'], [4, 'Sent from', 'keep'], [5, 'Going to', 'keep'], [6, 'At', 'keep'], [7, 'Sent on', 'date'], [9, 'Kind of message', 'keep'], [10, 'Message number', 'id'], [11, 'Real or a test', 'keep'], [12, 'Version', 'keep']],
  EVN: ['What happened', [1, 'Event', 'keep'], [2, 'Written down on', 'date'], [3, 'Planned for', 'date'], [5, 'Written down by', 'person'], [6, 'Happened on', 'date']],
  PID: ['The patient', [2, 'Old number', 'id'], [3, 'Their numbers', 'id'], [4, 'Other numbers', 'id'], [5, 'Name', 'person'], [6, 'Mother’s maiden name', 'person'], [7, 'Born', 'date'], [8, 'Sex', 'keep'], [9, 'Other names', 'person'], [10, 'Race', 'keep'], [11, 'Address', 'place'], [12, 'County', 'gone'], [13, 'Phone at home', 'phone'], [14, 'Phone at work', 'phone'], [15, 'Language', 'keep'], [16, 'Married or not', 'keep'], [17, 'Religion', 'gone'], [18, 'Account', 'id'], [19, 'Social security number', 'id'], [20, 'Driving licence', 'id'], [21, 'Mother’s number', 'id'], [22, 'Ethnic group', 'keep'], [23, 'Born in', 'gone'], [29, 'Died on', 'date'], [30, 'Has died', 'keep']],
  PD1: ['Their doctor', [3, 'Practice', 'gone'], [4, 'Doctor', 'person']],
  NK1: ['A relative', [2, 'Name', 'person'], [3, 'Related how', 'keep'], [4, 'Address', 'place'], [5, 'Phone', 'phone'], [6, 'Phone at work', 'phone'], [33, 'Their numbers', 'id']],
  PV1: ['The visit', [2, 'Kind of visit', 'keep'], [3, 'Where', 'keep'], [7, 'Doctor', 'person'], [8, 'Sent by doctor', 'person'], [9, 'Another doctor', 'person'], [17, 'Admitted by', 'person'], [18, 'Kind of patient', 'keep'], [19, 'Visit number', 'id'], [39, 'At', 'keep'], [44, 'Came in', 'date'], [45, 'Went home', 'date'], [50, 'Another visit number', 'id']],
  PV2: ['Why they came', [3, 'Reason', 'keep'], [8, 'Expected', 'date'], [9, 'Expected to leave', 'date']],
  ORC: ['The order', [1, 'What to do', 'keep'], [2, 'Order number', 'id'], [3, 'Their order number', 'id'], [9, 'Ordered on', 'date'], [10, 'Typed in by', 'person'], [12, 'Ordered by', 'person'], [14, 'Phone', 'phone']],
  OBR: ['The test', [2, 'Order number', 'id'], [3, 'Lab’s number', 'id'], [4, 'Test', 'keep'], [7, 'Taken on', 'date'], [10, 'Taken by', 'person'], [14, 'Got to the lab', 'date'], [16, 'Ordered by', 'person'], [17, 'Phone', 'phone'], [22, 'Reported on', 'date'], [24, 'Department', 'keep'], [25, 'Finished or not', 'keep'], [32, 'Read by', 'person']],
  OBX: ['A result', [2, 'Kind of answer', 'keep'], [3, 'What was measured', 'keep'], [5, 'Result', 'text'], [6, 'Unit', 'keep'], [7, 'Normal is', 'keep'], [8, 'High or low', 'keep'], [11, 'Finished or not', 'keep'], [14, 'Measured on', 'date'], [16, 'Checked by', 'person'], [19, 'Analysed on', 'date'], [23, 'Lab', 'keep'], [24, 'Lab’s address', 'gone'], [25, 'Lab’s director', 'person']],
  NTE: ['A note', [3, 'Note', 'text']],
  RXA: ['A vaccine or medicine', [3, 'Given on', 'date'], [4, 'Finished on', 'date'], [5, 'What', 'keep'], [6, 'How much', 'keep'], [7, 'Unit', 'keep'], [9, 'Note', 'text'], [10, 'Given by', 'person'], [11, 'Given at', 'keep'], [15, 'Batch', 'keep'], [16, 'Expires', 'keep'], [17, 'Made by', 'keep'], [20, 'Done or not', 'keep']],
  RXR: ['How it was given', [1, 'How', 'keep'], [2, 'Where on the body', 'keep']],
  AL1: ['An allergy', [2, 'Kind', 'keep'], [3, 'To what', 'keep'], [4, 'How bad', 'keep'], [5, 'What happens', 'text'], [6, 'Since', 'date']],
  DG1: ['What’s wrong', [3, 'Diagnosis', 'keep'], [4, 'In words', 'text'], [5, 'Found on', 'date'], [16, 'Found by', 'person']],
  MRG: ['Two records that are one person', [1, 'Old number', 'id'], [3, 'Old account', 'id'], [7, 'Old name', 'person']],
  IN1: ['Insurance', [2, 'Plan', 'keep'], [3, 'Company', 'keep'], [8, 'Group', 'id'], [12, 'Starts', 'date'], [13, 'Ends', 'date'], [16, 'In the name of', 'person'], [18, 'Born', 'date'], [19, 'Address', 'place'], [36, 'Policy number', 'id'], [49, 'Card number', 'id']],
  GT1: ['Who pays', [2, 'Number', 'id'], [3, 'Name', 'person'], [5, 'Address', 'place'], [6, 'Phone', 'phone'], [8, 'Born', 'date'], [12, 'Social security number', 'id']],
};
const STRUCTURE = new Set(['MSA', 'ERR', 'QAK', 'QPD', 'RCP', 'DSC', 'FHS', 'BHS', 'BTS', 'FTS']), COUNTER = { PID: [1], NK1: [1], PV1: [1], OBR: [1], OBX: [1, 4], NTE: [1, 2], AL1: [1], DG1: [1, 2, 6], IN1: [1], GT1: [1], RXA: [1, 2], EVN: [4] };

export function parse(text) {
  const raw = text.replace(/[\u000b\u001c\ufeff]/g, '').trim(), lines = raw.split(/\r\n|\r|\n/).map((l) => l.trim()).filter(Boolean);
  if (!lines.length) return null;
  if (!lines[0].startsWith('MSH')) throw new Error('It should start with the letters MSH.');
  const f = lines[0][3], [c, r, e, s] = lines[0].slice(4).split(f)[0];
  if (!f || !c) throw new Error('The first line is cut short.');
  return { f, c, r: r ?? '~', e: e ?? '\\', s: s ?? '&', segs: lines.map((l) => { const p = l.split(f); if (p[0] === 'MSH') p.splice(1, 0, f); return p; }), eol: /\r\n/.test(text) ? '\r\n' : /\n/.test(text) ? '\n' : '\r' };
}
const write = (m, segs) => segs.map((p) => p[0] === 'MSH' ? [p[0], ...p.slice(2)].join(m.f) : p.join(m.f)).join(m.eol);

/* ── saying it in words ── */
const plain = (m, v) => v.replaceAll(`${m.e}T${m.e}`, '&').replaceAll(`${m.e}S${m.e}`, '^').replaceAll(`${m.e}F${m.e}`, '|').replaceAll(`${m.e}R${m.e}`, '~').replaceAll(`${m.e}.br${m.e}`, ' ').replaceAll(`${m.e}E${m.e}`, '\\');
const TYPES = { ADT: 'About a patient’s stay', ORU: 'Test results', ORM: 'An order', OML: 'A lab order', VXU: 'A vaccination', ACK: 'A reply', SIU: 'An appointment', MDM: 'A document', DFT: 'A bill', RDE: 'A prescription' };
const EVENTS = { A01: 'somebody was admitted', A02: 'somebody was moved', A03: 'somebody went home', A04: 'somebody arrived', A05: 'somebody is expected', A08: 'their details changed', A11: 'an admission was cancelled', A13: 'going home was cancelled', A28: 'a new person was added', A31: 'a person’s details changed', A40: 'two records turned out to be one person', R01: 'new results', V04: 'a dose was recorded', O01: 'something was ordered' };
const CODES = { 'PID8': { M: 'Male', F: 'Female', O: 'Other', U: 'Not known' }, 'PID16': { S: 'Single', M: 'Married', D: 'Divorced', W: 'Widowed', A: 'Separated' }, 'PV12': { I: 'Staying in', O: 'Outpatient', E: 'Emergency', P: 'Before admission', R: 'Regular' }, 'OBX11': { F: 'Final', P: 'Not final yet', C: 'Corrected', X: 'Couldn’t be done', D: 'Deleted' }, 'OBR25': { F: 'Final', P: 'Not final yet', C: 'Corrected', X: 'Cancelled' }, 'OBX8': { H: 'High', L: 'Low', HH: 'Very high', LL: 'Very low', N: 'Normal', A: 'Unusual' }, 'MSH11': { P: 'Real', T: 'A test', D: 'For trying things out' }, 'RXA20': { CP: 'Done', RE: 'Refused', NA: 'Not given', PA: 'Partly done' }, 'OBX2': { NM: 'A number', ST: 'Words', TX: 'Words', CE: 'From a list', CWE: 'From a list', SN: 'A number', DT: 'A date', TS: 'A date' }, 'PID30': { Y: 'Yes', N: 'No' } };
export function day(v) {
  const x = /^(\d{4})(\d\d)?(\d\d)?(\d\d)?(\d\d)?/.exec(v); if (!x) return v;
  const [, y, mo, d, h, mi] = x, M = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  if (mo && (+mo < 1 || +mo > 12 || (d && (+d < 1 || +d > new Date(Date.UTC(+y, +mo, 0)).getUTCDate())))) return `${v}, which isn’t a real date`;
  return [d && +d, mo && M[mo - 1], y].filter(Boolean).join(' ') + (h ? ` at ${h}:${mi ?? '00'}` : '');
}
export function read(m) {
  return m.segs.map((p) => {
    const [name, ...rules] = FIELDS[p[0]] ?? ['Something I don’t know'], known = new Map(rules.map((x) => [x[0], x])), rows = [];
    p.forEach((v, i) => {
      if (!i || !v || (p[0] === 'MSH' && i < 3) || COUNTER[p[0]]?.includes(i)) return;
      const [, label, kind] = known.get(i) ?? [i, `Field ${i}`, 'text'];
      const say = v.split(m.r).map((one) => {
        const c = one.split(m.c).map((x) => plain(m, x));
        if (p[0] === 'MSH' && i === 9) return `${TYPES[c[0]] ?? c[0]}${EVENTS[c[1]] ? `: ${EVENTS[c[1]]}` : ''}`;
        if (p[0] === 'EVN' && i === 1) return EVENTS[one]?.replace(/^./, (x) => x.toUpperCase()) ?? one;
        if (CODES[p[0] + i]?.[one]) return CODES[p[0] + i][one];
        if (kind === 'date') return day(one);
        if (kind === 'person') { const n = /^\d/.test(c[0]) || (c.length > 2 && !c[0]) ? c.slice(1) : c; return [n[4], n[1], n[2], n[0], n[3]].filter(Boolean).join(' '); }
        if (kind === 'place') return [c[0], c[1], c[2], c[3], c[4]].filter(Boolean).join(', ');
        if (kind === 'phone') return c[0] || c.find((x) => /\d{4}/.test(x)) || c.join(' ').trim();
        if (kind === 'id') return c[0] + (c[4] ? ` (${{ MR: 'hospital number', SS: 'social security', VN: 'visit', DL: 'driving licence', PI: 'patient number', AN: 'account' }[c[4]] ?? c[4]})` : '');
        return (c.length > 1 && c[1] ? c[1] : c.filter(Boolean).join(' '));
      }).filter(Boolean).join(', ');
      if (say) rows.push([label, say, kind]);
    });
    return { code: p[0], name, rows, known: p[0] in FIELDS || STRUCTURE.has(p[0]) };
  });
}

/* ── the copy without the person ── */
// Mr White’s white cell count should still be a white cell count.
const CODED = new Set(['OBX3', 'OBR4', 'RXA5', 'PV23', 'DG13', 'AL13']);
function hash(s) { let a = 0xdeadbeef, b = 0x41c6ce57; for (const ch of s) { const k = ch.codePointAt(0); a = Math.imul(a ^ k, 2654435761); b = Math.imul(b ^ k, 1597334677); } a = Math.imul(a ^ a >>> 16, 2246822507) ^ Math.imul(b ^ b >>> 13, 3266489909); b = Math.imul(b ^ b >>> 16, 2246822507) ^ Math.imul(a ^ a >>> 13, 3266489909); return [a >>> 0, b >>> 0]; }
const FIRST = ['Alex', 'Sam', 'Robin', 'Jamie', 'Kit', 'Lee', 'Morgan', 'Taylor', 'Jess', 'Charlie'], word = (n) => { let s = ''; for (let i = 0; i < 6; i++) { s += (i % 2 ? 'aeiou' : 'bdfgklmnprstvz')[n % (i % 2 ? 5 : 14)]; n = Math.floor(n / (i % 2 ? 5 : 14)); } return s[0].toUpperCase() + s.slice(1); };
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), pad = (n, w = 2) => String(n).padStart(w, '0'), DAY = 864e5;

export function clean(m, secret) {
  const pid = m.segs.find((p) => p[0] === 'PID'), who = pid?.[3]?.split(m.r)[0].split(m.c)[0] || 'nobody', shift = -7 * (1 + hash(`${secret}|day|${who}`)[0] % 52), changes = [], found = [];
  const same = (v, kind) => { let i = 0; const h = [0, 1, 2].flatMap((k) => hash(`${secret}|${kind}|${v}|${k}`)).join(''); return v.replace(/[0-9A-Za-z]/g, (ch) => { const n = +h[i++ % h.length] + i; return /\d/.test(ch) ? n % 10 : String.fromCharCode((/[a-z]/.test(ch) ? 97 : 65) + (n * 7 + ch.charCodeAt(0)) % 26); }); };
  const person = (c, id) => { const h = hash(`${secret}|name|${c.join('^').toLowerCase()}`), at = id ? 1 : 0, out = c.map(() => ''); if (id && c[0]) out[0] = same(c[0], 'id'); if (c[at]) out[at] = word(h[0]); if (c[at + 1]) out[at + 1] = FIRST[h[1] % 10]; return out; };
  const move = (v) => {
    const x = /^(\d{4})(\d\d)(\d\d)(.*)$/.exec(v); if (!x) return /^\d{4}(\d\d)?$/.test(v) ? v.slice(0, 4) : v;
    const d = new Date(Date.UTC(+x[1], +x[2] - 1, +x[3])); if (d.getUTCMonth() !== +x[2] - 1 || d.getUTCDate() !== +x[3]) return v;
    const n = new Date(+d + shift * DAY); return pad(n.getUTCFullYear(), 4) + pad(n.getUTCMonth() + 1) + pad(n.getUTCDate()) + x[4];
  };
  const rule = (kind, v) => v.split(m.r).map((one) => {
    const c = one.split(m.c);
    if (kind === 'person') { const id = c.length > 1 && (/\d/.test(c[0]) || !c[0]); (id ? c.slice(1, 7) : c.slice(0, 5)).flatMap((x) => x.split(/[\s'-]+/)).forEach((x) => x.length > 1 && !/^(mrs|miss|dr|jr|sr|ii|iii|iv|the|de|la|le|el|al|van|von)$/i.test(x) && found.push([x.length > 2 ? 'name' : 'short', x])); if (id && c[0]) found.push(['id', c[0]]); return person(c, id).join(m.c).replace(new RegExp(`${esc(m.c)}+$`), ''); }
    if (kind === 'id') { if (c[0].replace(/\W/g, '').length > 3) found.push(['id', c[0]]); return [same(c[0], 'id'), ...c.slice(1)].join(m.c); }
    if (kind === 'date') { if (one.length >= 8) found.push(['date', one.slice(0, 8)]); return move(one); }
    if (kind === 'phone') { const n = one.replace(/\D/g, ''); if (n.length > 6) found.push(['phone', n]); return c.map((x) => /\d{3}.*\d{3}/.test(x) ? '555-555-0100' : /@/.test(x) ? 'nobody@example.com' : x).join(m.c); }
    if (kind === 'place') { if (c[0].length > 4) found.push(['street', c[0]]); if ((c[2] ?? '').length > 3) found.push(['town', c[2]]); return ['', '', '', c[3] ?? '', '', c[5] ?? ''].join(m.c).replace(new RegExp(`${esc(m.c)}+$`), ''); }
    return '';
  }).join(m.r);

  // First by field, then a sweep of everything left for what was found.
  const segs = m.segs.map((p) => [...p]), later = [];
  segs.forEach((p, si) => {
    const known = new Map((FIELDS[p[0]] ?? []).slice(1).map((x) => [x[0], x])), strange = !STRUCTURE.has(p[0]);
    p.forEach((v, i) => {
      if (!i || !v || (p[0] === 'MSH' && i < 3) || COUNTER[p[0]]?.includes(i)) return;
      const [, label, kind] = known.get(i) ?? [i, `${p[0]}, field ${i}`, 'text'];
      // A place nobody told me about could hold anything, so it gets pointed at.
      if (kind === 'keep' || kind === 'text') { later.push([si, i, label, kind, strange && !known.has(i)]); return; }
      const now = rule(kind, v); if (now !== v) changes.push({ seg: si, pos: i, label, was: v, now, how: 'field' }); p[i] = now;
    });
  });
  const kinds = { name: '[name]', short: '[name]', id: '[number]', phone: '[phone]', street: '[address]', town: '[town]', date: '[date]' };
  const forms = ([k, v]) => {
    if (k === 'date') { const [y, mo, d] = [v.slice(0, 4), v.slice(4, 6), v.slice(6, 8)], n = (x) => `0?${+x}`, mon = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'][mo - 1]; return `\\b(?:${y}[-/. ]?${mo}[-/. ]?${d}|(?:${n(d)}[-/. ]${n(mo)}|${n(mo)}[-/. ]${n(d)})[-/. ](?:${y}|${y.slice(2)})|${n(d)}(?:st|nd|rd|th)?[ -](?:of )?${mon}[a-z]*[ ,-]+(?:${y}|${y.slice(2)})|${mon}[a-z]*[ -]${n(d)}(?:st|nd|rd|th)?[ ,-]+(?:${y}|${y.slice(2)}))\\b`; }
    if (k === 'phone') return `\\(?${[...v].map(esc).join('[-. ()]*')}`;
    if (k === 'id') return `(?<![0-9A-Za-z])${v.split(/[-. ]/).map(esc).join('[-. ]?')}(?![0-9A-Za-z])`;
    // Somebody really is called An, so two-letter names only count with a capital.
    if (k === 'short') { const [a, b] = v; return `(?<![A-Za-z])(?:${a.toUpperCase()}${b.toLowerCase()}|${v.toUpperCase()})(?![A-Za-z])`; }
    return `(?<![A-Za-z])${esc(v).replace(/ +/g, ' +')}(?![A-Za-z])`;
  };
  const uniq = [...new Map(found.map((x) => [x.join('|').toLowerCase(), x])).values()].sort((a, b) => b[1].length - a[1].length).map((x) => [new RegExp(forms(x), x[0] === 'short' ? 'g' : 'gi'), kinds[x[0]]]);
  const loose = [[/\b[\w.+-]+@[\w-]+\.[\w.]+\b/g, '[email]'], [/(?<!\d)\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}(?!\d)/g, '[phone]'], [/(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)/g, '[number]'], [/\b(?:Mr|Mrs|Ms|Miss|Dr)\.? +[A-Z][\w'’-]+(?: +[A-Z][\w'’-]+)?/g, '[name]'], [/\b(?:\d{1,2}[-/]\d{1,2}[-/](?:19|20)?\d\d|(?:19|20)\d\d-\d\d-\d\d)\b/g, '[date]'], [/(?<![\d.])\d{7,}(?![\d.])/g, '[number]']];
  for (const [si, i, label, kind, strange] of later) {
    const was = segs[si][i]; let now = was; for (const [re, put] of uniq) if (!(put === '[name]' && CODED.has(segs[si][0] + i))) now = now.replace(re, put);
    if (kind === 'text' && !(segs[si][0] === 'OBX' && !/^(ST|TX|FT)?$/.test(segs[si][2]))) for (const [re, put] of loose) now = now.replace(re, put);
    if (now !== was) { changes.push({ seg: si, pos: i, label, was, now, how: 'sweep' }); segs[si][i] = now; }
    if (strange && /[A-Za-z]{3}/.test(now)) changes.push({ seg: si, pos: i, label, was: now, now, how: 'look' });
  }
  return { text: write(m, segs), changes, shift, segs };
}
