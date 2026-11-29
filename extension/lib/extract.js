// Read the text out of a resume file (PDF, Word .docx, or plain text), in the browser.
// Nothing is uploaded anywhere. Exposed as window.JobFillExtract for the options page.
import * as pdfjs from '../vendor/pdf.min.mjs';

pdfjs.GlobalWorkerOptions.workerSrc = new URL('../vendor/pdf.worker.min.mjs', import.meta.url).href;

function kindOf(file) {
  const n = (file.name || '').toLowerCase();
  if (file.type === 'application/pdf' || n.endsWith('.pdf')) return 'pdf';
  if (n.endsWith('.docx') || file.type === 'application/vnd.openxmlformats-officedocument.wordprocessingml.document') return 'docx';
  if (n.endsWith('.doc')) return 'doc';
  if (file.type.startsWith('text/') || /\.(txt|md|rtf)$/.test(n)) return 'text';
  return 'unknown';
}

// ---------- PDF ----------

async function pdfText(bytes) {
  const doc = await pdfjs.getDocument({ data: bytes, isEvalSupported: false, useSystemFonts: true }).promise;
  const lines = [];
  const links = [];
  for (let p = 1; p <= doc.numPages; p++) {
    const page = await doc.getPage(p);
    const { items } = await page.getTextContent();
    // Rebuild visual lines: group text runs by baseline, then order left to right.
    const rows = [];
    for (const it of items) {
      if (!it.str || !it.str.trim()) continue;
      const x = it.transform[4], y = it.transform[5];
      const h = Math.abs(it.transform[3]) || it.height || 10;
      let row = rows.find((r) => Math.abs(r.y - y) <= Math.max(2, h * 0.35));
      if (!row) rows.push(row = { y, parts: [] });
      row.parts.push({ x, w: it.width || 0, s: it.str, h });
    }
    rows.sort((a, b) => b.y - a.y);
    for (const r of rows) {
      r.parts.sort((a, b) => a.x - b.x);
      let line = '', end = null;
      for (const part of r.parts) {
        const gap = end == null ? 0 : part.x - end;
        // A wide gap usually separates columns/fields ("Austin, TX      ada@x.com").
        line += end == null ? '' : gap > part.h * 1.5 ? '  |  ' : gap > part.h * 0.15 ? ' ' : '';
        line += part.s;
        end = part.x + part.w;
      }
      lines.push(line.replace(/\s+/g, ' ').trim());
    }
    for (const a of await page.getAnnotations()) {
      if (a.subtype === 'Link' && a.url) links.push(a.url);
    }
  }
  return { text: lines.join('\n'), links, pages: doc.numPages };
}

// ---------- DOCX (a zip of XML files) ----------

async function unzipEntry(bytes, wanted) {
  const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let eocd = -1;
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 65557); i--) {
    if (dv.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
  }
  if (eocd < 0) throw new Error('Not a valid .docx file.');
  const count = dv.getUint16(eocd + 10, true);
  let off = dv.getUint32(eocd + 16, true);
  const dec = new TextDecoder();
  for (let i = 0; i < count; i++) {
    if (dv.getUint32(off, true) !== 0x02014b50) break;
    const method = dv.getUint16(off + 10, true);
    const csize = dv.getUint32(off + 20, true);
    const nlen = dv.getUint16(off + 28, true), xlen = dv.getUint16(off + 30, true), clen = dv.getUint16(off + 32, true);
    const local = dv.getUint32(off + 42, true);
    const name = dec.decode(bytes.subarray(off + 46, off + 46 + nlen));
    if (name === wanted) {
      const start = local + 30 + dv.getUint16(local + 26, true) + dv.getUint16(local + 28, true);
      const data = bytes.subarray(start, start + csize);
      if (method === 0) return dec.decode(data);
      if (method !== 8) throw new Error('Unsupported .docx compression.');
      const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
      return await new Response(stream).text();
    }
    off += 46 + nlen + xlen + clen;
  }
  return null;
}

async function docxText(bytes) {
  const xml = await unzipEntry(bytes, 'word/document.xml');
  if (!xml) throw new Error('This .docx has no document text.');
  const doc = new DOMParser().parseFromString(xml, 'application/xml');
  const W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
  const lines = [];
  for (const p of doc.getElementsByTagNameNS(W, 'p')) {
    let line = '';
    const walk = (n) => {
      for (const c of n.childNodes) {
        if (c.nodeType !== 1) continue;
        if (c.localName === 't') line += c.textContent;
        else if (c.localName === 'tab') line += '  |  ';
        else if (c.localName === 'br' || c.localName === 'cr') line += '\n';
        else if (c.localName !== 'p') walk(c);
      }
    };
    walk(p);
    lines.push(...line.split('\n').map((l) => l.replace(/\s+/g, ' ').trim()));
  }
  const links = [];
  const rels = await unzipEntry(bytes, 'word/_rels/document.xml.rels');
  if (rels) {
    const r = new DOMParser().parseFromString(rels, 'application/xml');
    for (const rel of r.getElementsByTagName('Relationship')) {
      if (/hyperlink$/.test(rel.getAttribute('Type') || '') && /^https?:/i.test(rel.getAttribute('Target') || '')) links.push(rel.getAttribute('Target'));
    }
  }
  return { text: lines.filter((l, i, a) => l || (a[i - 1] && a[i - 1] !== '')).join('\n'), links, pages: null };
}

/** Returns { text, links, pages } or throws an Error with a user-readable message. */
export async function extractResume(file) {
  const kind = kindOf(file);
  const bytes = new Uint8Array(await file.arrayBuffer());
  if (kind === 'pdf') {
    const r = await pdfText(bytes);
    if (r.text.replace(/\s/g, '').length < 20) {
      throw new Error('This PDF has no readable text — it is probably a scanned image. Export your resume from Word/Google Docs as a PDF instead, or paste the text below.');
    }
    return r;
  }
  if (kind === 'docx') return docxText(bytes);
  if (kind === 'text') return { text: new TextDecoder().decode(bytes), links: [], pages: null };
  if (kind === 'doc') throw new Error('Old Word .doc files can\'t be read — save it as .docx or PDF. (It can still be uploaded to applications as-is.)');
  throw new Error('Unsupported file type — use PDF, .docx or .txt.');
}

window.JobFillExtract = { extractResume };
