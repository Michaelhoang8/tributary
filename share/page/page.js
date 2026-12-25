
const $ = (id) => document.getElementById(id), el = (t, x) => { const e = document.createElement(t); if (x !== undefined) e.textContent = x; return e; };
const COLORS = { MSH: '#d7ddff', EVN: '#ffc928', PID: '#f0353f', NK1: '#ff8ac0', PV1: '#12b76a', PV2: '#12b76a', ORC: '#ffc928', OBR: '#6d8dff', OBX: '#8fa8ff', NTE: '#ffc928', RXA: '#12b76a', AL1: '#ff8ac0', MRG: '#ff8ac0' };
const TRY = [
  ['MSH|^~\\&|CLINLAB|NORTHGATE LAB|EHR|NORTHGATE HEALTH|20250310081500||ORU^R01^ORU_R01|LAB00042|P|2.5.1', 'PID|1||N2762257^^^REG^MR~999-27-7063^^^SSA^SS||White^Anna^Jo||19590830|F|||807 Jenkins Lane^^Needham^MA^02492||555-774-8505^PRN^PH', 'OBR|1||ACC99812|6690-2^White blood cells^LN|||20250309070000|||||||||1234567^Okafor^Grace^^^Dr', 'OBX|1|NM|6690-2^White blood cells^LN||6.4|10*3/uL|4-11|N|||F|||20250309070000', 'NTE|1||Rang Mrs White on 555 774 8505, no answer. Told her husband Tom.', 'ZLB|1|OLD REF N2762257|WHITE, ANNA'],
  ['MSH|^~\\&|FRONTDESK|NORTHGATE HEALTH|EHR|HIE|20250620091402||ADT^A04^ADT_A01|ADT77120|P|2.5.1', 'EVN|A04|20250620091402', 'PID|1||N1180432^^^REG^MR||Silva^Marco||19880214|M|||12 Harbour Street^^Quincy^MA^02169||555-201-7788^PRN^PH|||M', 'NK1|1|Silva^Renata|SPO||555-201-7790', 'PV1|1|O|^^^EYE CLINIC||||||||||||||||V5529981^^^REG^VN|||||||||||||||||||||||||20250620091402', 'PV2|||367498001^Hay fever^SCT', 'AL1|1|DA|7980^Penicillin^RXNORM|SV|Marco says it brings him out in a rash'],
  ['MSH|^~\\&|PHARMACY|HARBOUR PHARMACY|REGISTRY|HIE|20241014153000||VXU^V04^VXU_V04|VX00317|P|2.5.1', 'PID|1||441039745^^^RX^MR||An^Linh||20190503|F|||5 Birch Court^^Salem^MA^01970', 'ORC|RE||RX53263871', 'RXA|0|1|20241014152500|20241014152500|140^Flu vaccine^CVX|0.5|mL^mL^UCUM||An was very brave||||||||||CP'],
];
let secret = String(Math.random()), last = null;
function go() {
  const copy = $('copy'), list = $('pills'); copy.replaceChildren(); list.replaceChildren(); $('warn').textContent = ''; last = null;
  let m; try { m = parse($('raw').value); } catch (e) { $('warn').textContent = e.message; return; }
  if (!m) return;
  last = clean(m, secret); const at = new Map(last.changes.map((c) => [`${c.seg}|${c.pos}`, c]));
  last.segs.forEach((p, si) => {
    const line = el('div'); p.forEach((v, i) => {
      if (p[0] === 'MSH' && i === 1) return; if (i) line.append(m.f);
      const c = at.get(`${si}|${i}`); if (!c) { line.append(v); return; }
      const k = el('mark', v || '\u00a0'); if (c.how !== 'field') k.className = c.how; k.title = c.label; line.append(k);
    }); copy.append(line);
  });
  for (const s of read(m)) {
    const li = el('li'), dl = el('dl'); li.className = 'pill'; li.style.setProperty('--c', COLORS[s.code] ?? '#d7ddff'); li.append(el('strong', s.name), dl);
    for (const [label, say] of s.rows) { const d = el('div'); d.append(el('dt', label), el('dd', say)); dl.append(d); }
    list.append(li);
  }
}
$('raw').oninput = go; $('new').onclick = () => { secret = String(Math.random()); go(); };
for (const b of document.querySelectorAll('[data-try]')) b.onclick = () => { $('raw').value = TRY[b.dataset.try].join('\n'); go(); };
$('take').onclick = async () => { if (!last) return; try { await navigator.clipboard.writeText(last.text); $('take').textContent = 'Copied'; } catch { getSelection().selectAllChildren($('copy')); $('take').textContent = 'Press Ctrl and C'; } setTimeout(() => { $('take').textContent = 'Copy it'; }, 1800); };
$('save').onclick = () => { if (!last) return; const a = el('a'); a.href = URL.createObjectURL(new Blob([last.text], { type: 'text/plain' })); a.download = 'safe-copy.hl7'; a.click(); };
$('raw').value = TRY[0].join('\n'); go();
