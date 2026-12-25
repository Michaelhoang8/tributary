// Cleans every message in the pretend hospital's feed, then looks for the real person in what's left.
//   python -m tributary simulate && node share/measure.mjs
import { readFileSync, writeFileSync } from 'node:fs';
import { clean, parse } from './hl7.js';

const here = (p) => new URL(p, import.meta.url), low = (s) => s.toLowerCase();
const feed = readFileSync(here('../build/feed/feed.ndjson'), 'utf8').trim().split('\n').map((l) => JSON.parse(l));

// Notes like the ones people really type, with the person in them in all sorts of ways.
const NOTES = [
  ['name', (p) => `Spoke to ${p.first} about fasting before the next one.`],
  ['name', (p) => `${p.last.toUpperCase()}, ${p.first.toUpperCase()} NOT IN WAITING ROOM X2`],
  ['name', (p) => `Mrs ${p.last} is anxious about needles.`],
  ['born', (p) => `Checked against wristband, DOB ${+p.d}/${+p.m}/${p.y}.`],
  ['born', (p) => `Pt confirmed born ${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][p.m - 1]} ${+p.d}, ${p.y}`],
  ['phone', (p) => p.phone && `Please ring back on ${p.phone.replaceAll('-', ' ')}`],
  ['street', (p) => p.street && `Home visit to ${low(p.street)} on Thursday.`],
  ['number', (p) => `See also chart ${p.mrn}.`],
];
export function person(m) {
  const pid = m.segs.find((s) => s[0] === 'PID'); if (!pid) return null;
  const [last, first] = pid[5].split('^'), b = pid[7]; if (!/^\d{8}/.test(b) || !first) return null;
  return { last, first, y: b.slice(0, 4), m: b.slice(4, 6), d: b.slice(6, 8), street: pid[11]?.split('^')[0], town: pid[11]?.split('^')[2], phone: pid[13]?.split('^')[0], mrn: pid[3].split('~')[0].split('^')[0], ssn: pid[3].split('~').map((x) => x.split('^')).find((x) => x[4] === 'SS')?.[0] };
}
const whole = (hay, w) => w && new RegExp(`(?<![a-z0-9])${low(w).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![a-z0-9])`).test(low(hay));
export const left = (p, text) => ({
  name: whole(text, p.last) || whole(text, p.first), street: whole(text, p.street), town: whole(text, p.town), number: whole(text, p.mrn) || whole(text, p.ssn),
  phone: !!p.phone && text.replace(/\D/g, '').includes(p.phone.replace(/\D/g, '')), born: new RegExp(`\\|${p.y}${p.m}${p.d}(?!\\d)`).test(text) || new RegExp(`\\b0?${+p.d}/0?${+p.m}/${p.y}|\\b${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][p.m - 1]} ${+p.d}, ${p.y}`).test(text),
});

// What most people do: cross out the patient line and send the rest.
const crossed = (m) => m.segs.map((s) => s[0] === 'PID' ? 'PID|' : s.join('|')).join('\r');

if (process.argv[1]?.endsWith('measure.mjs')) {
  const tally = () => ({ messages: 0, leaked: 0, name: 0, born: 0, phone: 0, street: 0, town: 0, number: 0 }), out = { plain: { crossed: tally(), copy: tally() }, notes: { crossed: tally(), copy: tally() }, unread: 0, nobody: 0, visit: 0 };
  const add = (t, r) => { t.messages++; if (Object.values(r).some(Boolean)) t.leaked++; for (const k in r) t[k] += r[k] ? 1 : 0; };
  feed.forEach((row, i) => {
    let m; try { m = parse(row.raw); } catch { out.unread++; return; }
    const p = person(m); if (!p) { out.nobody++; return; }
    add(out.plain.crossed, left(p, crossed(m))); add(out.plain.copy, left(p, clean(m, 'a secret').text));
    const [, say] = NOTES[i % NOTES.length], note = say(p); if (!note) return;
    const n = parse(`${row.raw}\rNTE|1||${note}`), got = left(p, clean(n, 'a secret').text); if (process.env.SHOW && Object.values(got).some(Boolean)) console.log(note, '=>', clean(n, 'a secret').text.split('\r').at(-1)); add(out.notes.crossed, left(p, crossed(n))); add(out.notes.copy, got);
  });
  writeFileSync(here('results.json'), JSON.stringify(out, null, 1) + '\n'); console.log(JSON.stringify(out));
}
