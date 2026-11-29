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

  function fromText(text) {
    const out = {};
    const lines = String(text || '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    const email = text.match(EMAIL);
    if (email) out.email = email[0];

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
    const nameLine = lines.slice(0, 5).find((l) => /^[A-Z][A-Za-z'’.-]+(?:\s+[A-Z][A-Za-z'’.-]+){1,3}$/.test(l) && !/resume|curriculum|vitae/i.test(l));
    if (nameLine) {
      const parts = nameLine.split(/\s+/);
      out.firstName = parts[0];
      out.lastName = parts[parts.length - 1];
      out.fullName = nameLine;
    }

    // "City, ST 12345" in the header
    for (const l of lines.slice(0, 8)) {
      const m = l.match(/([A-Z][A-Za-z .'-]+),\s*([A-Z]{2})(?:\s+(\d{5}(?:-\d{4})?))?\b/);
      if (m) {
        out.city = m[1].trim().split(/\s*[|•·]\s*/).pop();
        out.state = m[2];
        if (m[3]) out.postalCode = m[3];
        out.location = `${out.city}, ${out.state}`;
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
    const e = (j.education || [])[0];
    if (e) { if (e.institution) out.school = e.institution; if (e.studyType) out.degree = e.studyType; if (e.area) out.major = e.area; }
    return out;
  }

  const api = { fromText, fromJsonResume };
  root.JobFillImporter = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : self);
