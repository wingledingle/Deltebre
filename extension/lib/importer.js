/*
 * Pull profile suggestions out of resume text or a JSON Resume file.
 * These are only SUGGESTIONS: the options page marks every imported value
 * for the user to confirm before it is saved and ever used to fill a form.
 */
(function (root) {
  'use strict';

  const EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/;
  const PHONE = /(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)|\d{2,4})[\s.-]?\d{3,4}[\s.-]?\d{3,4}/;
  const URL_RE = /\b(?:https?:\/\/)?(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:\/[^\s,;|)]*)?/gi;

  function cleanUrl(u) {
    u = u.replace(/[.)\]]+$/, '');
    return /^https?:\/\//i.test(u) ? u : 'https://' + u;
  }

  function titleCase(w) { return w.charAt(0) + w.slice(1).toLowerCase(); }

  function fromText(text, links) {
    const out = {};
    text = String(text || '');
    // Link targets hidden behind words like "LinkedIn" in the PDF/Word file.
    if (links && links.length) text += '\n' + links.filter((l) => !/^mailto:/i.test(l)).join('\n');
    const mail = (links || []).find((l) => /^mailto:/i.test(l));
    const lines = String(text || '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    const email = text.match(EMAIL);
    if (email) out.email = email[0];
    else if (mail) out.email = mail.replace(/^mailto:/i, '').split('?')[0];

    // Phone: first match on a line that isn't a date range.
    for (const l of lines.slice(0, 15)) {
      const m = l.replace(EMAIL, ' ').match(PHONE);
      if (m && m[0].replace(/\D/g, '').length >= 10 && !/\b(19|20)\d{2}\s*[-–]\s*((19|20)\d{2}|present)/i.test(l)) { out.phone = m[0].trim(); break; }
    }

    const urls = (text.replace(EMAIL, ' ').match(URL_RE) || []).map(cleanUrl);
    for (const u of urls) {
      if (/linkedin\.com\/in\//i.test(u) && !out.linkedin) out.linkedin = u;
      else if (/github\.com\/[^/\s]+/i.test(u) && !out.github) out.github = u;
    }
    const site = urls.find((u) => !/linkedin\.com|github\.com|gmail\.com|outlook\.com|yahoo\.com/i.test(u) && /\.[a-z]{2,}(\/|$)/i.test(u));
    if (site) out.website = site;

    // Name: the first line that looks like 2-4 capitalized words and nothing else.
    let nameLine = lines.slice(0, 5).find((l) => /^[A-Z][A-Za-z'’.-]+(?:\s+[A-Z][A-Za-z'’.-]+){1,3}$/.test(l) && !/resume|curriculum|vitae/i.test(l));
    if (nameLine && nameLine === nameLine.toUpperCase()) {
      nameLine = nameLine.split(/\s+/).map((w) => w.split('-').map(titleCase).join('-')).join(' ');
    }
    if (nameLine) {
      const parts = nameLine.split(/\s+/);
      out.firstName = parts[0];
      out.lastName = parts[parts.length - 1];
      out.fullName = nameLine;
    }

    // "City, ST 12345" (or "City, Texas") in the header
    const F = root.JobFillFields;
    const stateNames = F ? Object.values(F.US_STATES).join('|') : 'x^';
    const LOC = new RegExp(`([A-Z][A-Za-z.'-]+(?: [A-Z][A-Za-z.'-]+){0,3}),\\s*([A-Z]{2}|${stateNames})(?:\\s+(\\d{5}(?:-\\d{4})?))?\\b`);
    for (const l of lines.slice(0, 8)) {
      const m = l.match(LOC);
      if (m) {
        out.city = m[1].trim();
        out.state = m[2];
        if (m[3]) out.postalCode = m[3];
        out.location = `${out.city}, ${out.state}`;
        if (F) {
          const abbr = Object.keys(F.US_STATES).find((k) => k === m[2] || F.US_STATES[k] === m[2]);
          if (abbr) out.country = ['AB', 'BC', 'MB', 'NB', 'NL', 'NS', 'ON', 'PE', 'QC', 'SK'].includes(abbr) ? 'Canada' : 'United States';
        }
        break;
      }
    }
    return out;
  }

  function fromJsonResume(j) {
    const b = j.basics || {};
    const loc = b.location || {};
    const out = {};
    if (b.name) {
      out.fullName = b.name;
      const parts = b.name.trim().split(/\s+/);
      if (parts.length >= 2) { out.firstName = parts[0]; out.lastName = parts[parts.length - 1]; }
    }
    if (b.email) out.email = b.email;
    if (b.phone) out.phone = b.phone;
    if (b.url || b.website) out.website = b.url || b.website;
    if (loc.address) out.addressLine1 = loc.address;
    if (loc.city) out.city = loc.city;
    if (loc.region) out.state = loc.region;
    if (loc.postalCode) out.postalCode = loc.postalCode;
    if (loc.countryCode) out.country = loc.countryCode === 'US' ? 'United States' : loc.countryCode;
    if (loc.city && loc.region) out.location = `${loc.city}, ${loc.region}`;
    for (const p of b.profiles || []) {
      const n = String(p.network || '').toLowerCase();
      if (n.includes('linkedin') && p.url) out.linkedin = p.url;
      if (n.includes('github') && p.url) out.github = p.url;
    }
    const w = (j.work || []).find((x) => !x.endDate) || (j.work || [])[0];
    if (w) { if (w.name || w.company) out.currentCompany = w.name || w.company; if (w.position) out.currentTitle = w.position; }
    const yr = (d) => (String(d || '').match(/^(\d{4})/) || [])[1] || '';
    out.education = (j.education || []).slice(0, 5).map((x) => ({ school: x.institution || '', degree: x.studyType || '', major: x.area || '', startYear: yr(x.startDate), endYear: yr(x.endDate) }));
    out.jobs = (j.work || []).slice(0, 8).map((x) => ({ company: x.name || x.company || '', title: x.position || '', location: x.location || '', startYear: yr(x.startDate), endYear: yr(x.endDate) }));
    const e = (j.education || [])[0];
    if (e) { if (e.institution) out.school = e.institution; if (e.studyType) out.degree = e.studyType; if (e.area) out.major = e.area; }
    return out;
  }

  const api = { fromText, fromJsonResume };
  root.JobFillImporter = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : self);
