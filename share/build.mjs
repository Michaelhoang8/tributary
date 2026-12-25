// Packs the page and its lettering into one file: node share/build.mjs
import { readFileSync, writeFileSync } from 'node:fs';
import { FIELDS } from './hl7.js';

const here = (p) => new URL(p, import.meta.url), text = (p) => readFileSync(here(p), 'utf8').replaceAll('\r\n', '\n');
const font = (n) => readFileSync(here(`../site/fonts/gabarito-latin-${n}-normal.woff2`)).toString('base64');

export function page() {
  const r = JSON.parse(text('results.json')), n = (x) => x.toLocaleString('en-CA');
  const put = { TEXT: font(500), FAT: font(900), CODE: (text('hl7.js') + text('page/page.js')).replaceAll('export ', ''), KNOWN: Object.keys(FIELDS).length, PLAIN: n(r.plain.copy.messages), NOTES: n(r.notes.copy.messages), LEFT: r.plain.copy.leaked + r.notes.copy.leaked === 0 ? 'none' : r.plain.copy.leaked + r.notes.copy.leaked };
  return text('page/source.html').replace(/@@([A-Z]+)@@/g, (_, k) => { if (!(k in put)) throw new Error(k); return put[k]; });
}

if (process.argv[1]?.endsWith('build.mjs')) writeFileSync(here('../site/share.html'), page());
