import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { page } from './build.mjs';
import { clean, day, parse, read } from './hl7.js';

const MSG = ['MSH|^~\\&|LAB|NORTHGATE|EHR|HIE|20250310081500||ORU^R01^ORU_R01|MSG00042|P|2.5.1', 'PID|1||N2762257^^^REG^MR~999-27-7063^^^SSA^SS||White^Anna^Jo||19590830|F|||807 Jenkins Lane^^Needham^MA^02492||555-774-8505^PRN^PH', 'NK1|1|White^Tom|SPO||555-774-8506', 'OBR|1||ACC99812|6690-2^White blood cells^LN|||20250309070000', 'OBX|1|NM|6690-2^White blood cells^LN||6.4|10*3/uL|4-11|N|||F|||20250309070000', 'NTE|1||Rang Mrs White on 555 774 8505. Anna was born 30 Aug 1959, not 1958. Ask Tom. Chart N2762257.', 'ZXX|1|Old system says WHITE, ANNA'].join('\r');
const said = (code) => read(parse(MSG)).find((s) => s.code === code).rows.map(([a, b]) => `${a}: ${b}`);

test('it says what a message is about in plain words', () => {
  assert.deepEqual(said('PID').slice(0, 3), ['Their numbers: N2762257 (hospital number), 999-27-7063 (social security)', 'Name: Anna Jo White', 'Born: 30 August 1959']);
  assert.ok(said('MSH').includes('Kind of message: Test results: new results'));
  assert.ok(said('OBX').includes('Result: 6.4') && said('OBX').includes('High or low: Normal'));
  assert.equal(day('20250230'), '20250230, which isn’t a real date');
});

test('the person is gone from the copy, notes and all', () => {
  const { text, changes } = clean(parse(MSG), 'k');
  for (const bad of ['Anna', 'ANNA', 'Tom', 'Jenkins', 'Needham', '02492', '774', 'N2762257', '999-27-7063', '19590830', '30 Aug', 'ACC99812', 'Mrs White']) assert.ok(!text.includes(bad), bad);
  assert.ok(changes.some((c) => c.how === 'look' && c.label.startsWith('ZXX')), 'a part nobody knows is pointed at');
});

test('a name in the wrong place is pointed at', () => {
  const { changes } = clean(parse(MSG.replace('20250309070000\rOBX', '20250309070000||||||||77^Okafor^Grace\rOBX')), 'k');
  assert.ok(changes.some((c) => c.how === 'look' && c.label === 'OBR, field 15'));
});

test('what the message is for is still there', () => {
  const m = clean(parse(MSG), 'k').text;
  assert.equal(m.match(/6690-2\^White blood cells\^LN/g).length, 2);
  assert.ok(m.includes('|6.4|10*3/uL|4-11|N|'));
  assert.equal(m.split('\r').length, MSG.split('\r').length);
  assert.deepEqual(m.split('\r').map((l) => l.split('|').length), MSG.split('\r').map((l) => l.split('|').length));
});

test('the same person gets the same made-up name every time, and the gaps between days stay', () => {
  const a = parse(clean(parse(MSG), 'k').text), b = parse(clean(parse(MSG.replace('20250309070000', '20250316070000').replace('MSG00042', 'MSG00043')), 'k').text), c = parse(clean(parse(MSG), 'other').text);
  const at = (m, seg, i) => m.segs.find((s) => s[0] === seg)[i], ms = (v) => Date.UTC(v.slice(0, 4), v.slice(4, 6) - 1, v.slice(6, 8));
  assert.equal(at(a, 'PID', 5), at(b, 'PID', 5)); assert.equal(at(a, 'PID', 3), at(b, 'PID', 3));
  assert.notEqual(at(a, 'PID', 5), at(c, 'PID', 5));
  assert.equal(ms(at(b, 'OBR', 7)) - ms(at(a, 'OBR', 7)), 7 * 864e5);
  assert.equal(new Date(ms(at(a, 'MSH', 7))).getUTCDay(), 1, 'a Monday is still a Monday');
});

test('somebody really can be called An', () => {
  const m = clean(parse(MSG.replace('Anna^Jo', 'An').replace('Anna was', 'An was an hour late, and').replace('ANNA', 'AN')), 'k').text;
  assert.ok(m.includes('[name] was an hour late')); assert.ok(!/\bAN\b/.test(m));
});

test('odd endings and stray marks are fine, and nonsense is turned down', () => {
  assert.equal(parse(`\u000b${MSG}\r\u001c\r`).segs.length, 7);
  assert.equal(parse(MSG.replaceAll('\r', '\n')).segs.length, 7);
  assert.throws(() => parse('hello'), /MSH/);
  assert.equal(parse('  '), null);
});

test('what the page says is what was measured', () => {
  const r = JSON.parse(readFileSync(new URL('results.json', import.meta.url)));
  assert.equal(r.plain.copy.leaked, 0); assert.equal(r.notes.copy.leaked, 0);
  assert.equal(r.notes.crossed.leaked, r.notes.crossed.messages);
});

test('the committed page is current', () => assert.equal(readFileSync(new URL('../site/share.html', import.meta.url), 'utf8').replaceAll('\r\n', '\n'), page()));
