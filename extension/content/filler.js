/*
 * In-page form filler. Injected on demand (never runs until you click "Fill").
 *
 * Correctness rules, in priority order:
 *  1. Never submit. While it works, a capture-phase listener blocks every form submission. The only
 *     things it clicks are dropdown options and "Yes"/"No" answer buttons.
 *  2. Never overwrite a field that already has a value.
 *  3. Fill only when exactly one profile field matches with high confidence. If signals conflict
 *     (label vs. name vs. autocomplete), ask the user.
 *  4. Never answer sensitive questions (EEO, disability, veteran, DOB, SSN, ...).
 *  5. Never fill fields that are about another person (references, emergency contact, past employer).
 *  6. Wait for the page to finish loading first. After filling, re-read every field, and count an
 *     upload as done only if the site shows the file name.
 *  7. Report everything it did NOT fill that looks required, so nothing slips by.
 */
(function () {
  'use strict';
  if (window.__jobFill) return;
  const F = globalThis.JobFillFields;
  if (!F) throw new Error('JobFillFields not loaded');
  const { norm, normCore, digits } = F;

  const TEXT_TYPES = new Set(['', 'text', 'email', 'tel', 'url', 'number', 'search']);
  const PANEL_ID = '__jobfill_panel_host';
  const COLORS = { ok: '#16a34a', warn: '#d97706', skip: '#9ca3af' };
  const REQ_MARK = /[*✱∗⁎＊✲✳†]/;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  // Prefix tokens that are allowed in front of a matching name/id ("job_application[first_name]").
  const GENERIC_ATTR_TOKENS = new Set(['job', 'application', 'applicant', 'candidate', 'input', 'field', 'form',
    'contact', 'personal', 'info', 'information', 'details', 'detail', 'legal', 'section', 'name', 'address',
    'phone', 'user', 'profile', 'basic', 'your', 'my', 'me', 'person', 'data', 'value', 'txt', 'text', 'fld',
    'cards', 'card', 'urls', 'social', 'links', 'link', 'primary', 'home', 'current', 'main', 'systemfield']);

  // ---------- DOM helpers ----------

  function allControls(rootNode) {
    const out = [];
    const walk = (node) => {
      node.querySelectorAll('input, select, textarea').forEach((el) => out.push(el));
      node.querySelectorAll('*').forEach((el) => { if (el.shadowRoot) walk(el.shadowRoot); });
    };
    walk(rootNode);
    return out;
  }

  function isVisible(el) {
    if (!el || !el.isConnected) return false;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden') return false;
    return el.getClientRects().length > 0;
  }

  /** Visible text only: hidden status messages ("Couldn't auto-read resume") are ignored. */
  function textOf(node) {
    if (!node) return '';
    let out = '';
    const walk = (n) => {
      if (n.nodeType === 3) { out += n.textContent; return; }
      if (n.nodeType !== 1) return;
      if (n.matches('input, select, textarea, option, script, style, noscript, button, svg, [aria-hidden="true"]')) return;
      if (n.isConnected) {
        const st = getComputedStyle(n);
        if (st.display === 'none' || st.visibility === 'hidden') return;
      }
      for (const c of n.childNodes) walk(c);
      out += ' ';
    };
    walk(node);
    return out.replace(/\s+/g, ' ').trim();
  }

  function byIds(ids, root) {
    return String(ids || '').split(/\s+/).filter(Boolean)
      .map((id) => textOf(root.getElementById(id))).filter(Boolean).join(' ');
  }

  const hasControl = (n) => n.nodeType === 1 &&
    (n.matches('input:not([type=hidden]), select, textarea') || !!n.querySelector('input:not([type=hidden]), select, textarea'));

  /** Text placed just before an element (e.g. <div class="label">Phone</div><div><input></div>). */
  function nearbyText(el) {
    let node = el;
    for (let depth = 0; depth < 5 && node; depth++) {
      let sib = node.previousSibling;
      while (sib) {
        if (sib.nodeType === 3) {
          const t = sib.textContent.replace(/\s+/g, ' ').trim();
          if (t) return t.length <= 250 ? t : '';
        } else if (sib.nodeType === 1) {
          if (sib.matches('button, [role=button], script, style')) { sib = sib.previousSibling; continue; }
          if (hasControl(sib)) return '';            // that text belongs to another field
          const t = textOf(sib);
          if (t) return t.length <= 250 ? t : '';
        }
        sib = sib.previousSibling;
      }
      node = node.parentElement;
      if (!node || node.matches('form, body, fieldset')) break;
      if (node.querySelectorAll('input:not([type=hidden]):not([type=radio]):not([type=checkbox]), select, textarea').length > 1) break;
    }
    return '';
  }

  const GENERIC_LABEL = /^(attach|upload|upload file|browse|choose file|select file|drop files? here|or)$/;

  function ownLabel(el) {
    const root = el.getRootNode().getElementById ? el.getRootNode() : el.ownerDocument;
    const lb = el.getAttribute('aria-labelledby');
    if (lb) { const t = byIds(lb, root); if (t) return { text: t, src: 'aria-labelledby' }; }
    if (el.labels && el.labels.length) {
      for (const l of el.labels) {
        const t = textOf(l) || (l.textContent || '').replace(/\s+/g, ' ').trim();
        if (t && !GENERIC_LABEL.test(norm(t))) return { text: t, src: 'label' };
      }
    }
    const al = el.getAttribute('aria-label');
    if (al && al.trim() && !GENERIC_LABEL.test(norm(al))) return { text: al.trim(), src: 'aria-label' };
    const group = el.closest('[role=group][aria-labelledby], [role=radiogroup][aria-labelledby]');
    if (group) { const t = byIds(group.getAttribute('aria-labelledby'), root); if (t) return { text: t, src: 'group' }; }
    const t = nearbyText(el);
    if (t) return { text: t, src: 'nearby' };
    return { text: '', src: '' };
  }

  function textBefore(node) {
    let sib = node.previousSibling;
    while (sib) {
      if (sib.nodeType === 3 && sib.textContent.trim()) return sib.textContent.replace(/\s+/g, ' ').trim();
      if (sib.nodeType === 1 && !sib.matches('script, style')) { if (hasControl(sib)) return ''; const t = textOf(sib); if (t) return t; }
      sib = sib.previousSibling;
    }
    return '';
  }

  /** Question text for a group of related elements (radios, a Yes/No button pair). */
  function groupQuestion(members) {
    const first = members[0];
    const root = first.getRootNode().getElementById ? first.getRootNode() : first.ownerDocument;
    const group = first.closest('[role=radiogroup], [role=group]');
    if (group && members.every((m) => group.contains(m))) {
      const t = byIds(group.getAttribute('aria-labelledby'), root) || (group.getAttribute('aria-label') || '').trim();
      if (t) return t;
    }
    const fs = first.closest('fieldset');
    if (fs && members.every((r) => fs.contains(r))) {
      const lg = fs.querySelector('legend');
      if (lg && textOf(lg)) return textOf(lg);
    }
    let c = first.parentElement;
    while (c && !members.every((r) => c.contains(r))) c = c.parentElement;
    for (let i = 0; c && i < 5 && !c.matches('form, body'); i++) {
      // A <label> that isn't one of the option labels (e.g. Ashby's question title).
      const lab = [...c.querySelectorAll('label, legend, [class*=label], [class*=title], [class*=question]')]
        .find((l) => !members.some((m) => l.contains(m) || m.contains(l)) && !hasControl(l) && textOf(l));
      if (lab && lab.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING) {
        if (/required/i.test(typeof lab.className === 'string' ? lab.className : '')) members.requiredHint = true;
        return textOf(lab);
      }
      const t = textBefore(c);
      if (t) return t;
      c = c.parentElement;
    }
    return '';
  }

  /** Is the element holding this group's question text styled as required (e.g. class "_required_x")? */
  function questionMarkedRequired(c) {
    if (!c.label) return false;
    let a = c.els[0].parentElement;
    for (let i = 0; a && i < 4; i++, a = a.parentElement) {
      const hit = [...a.querySelectorAll('label, legend, [class*=label], [class*=title], [class*=question]')]
        .find((n) => /required/i.test(typeof n.className === 'string' ? n.className : '') && textOf(n) === c.label);
      if (hit) return true;
    }
    return false;
  }

  function radioOptionText(r) {
    if (r.labels && r.labels.length) { const t = textOf(r.labels[0]); if (t) return t; }
    const al = r.getAttribute('aria-label'); if (al) return al;
    let s = r.nextSibling;
    while (s && s.nodeType === 3 && !s.textContent.trim()) s = s.nextSibling;
    if (s) { const t = s.nodeType === 3 ? s.textContent.trim() : textOf(s); if (t && t.length < 80) return t; }
    return r.value || '';
  }

  /** Nearest section heading before the element (inside its form), plus enclosing fieldset legends. */
  function sectionContext(el) {
    const parts = [];
    let fs = el.closest('fieldset');
    while (fs) { const lg = fs.querySelector(':scope > legend'); if (lg) parts.push(textOf(lg)); fs = fs.parentElement && fs.parentElement.closest('fieldset'); }
    const scope = el.closest('form') || el.ownerDocument.body;
    const heads = scope.querySelectorAll('h1, h2, h3, h4, h5, h6, [role=heading], legend');
    let last = null;
    for (const h of heads) {
      if (h.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) last = h; else break;
    }
    if (last) { const t = textOf(last); if (t.length < 80) parts.push(t); }
    return parts.join(' | ');
  }

  function attrStrings(el) {
    return ['name', 'id', 'data-automation-id', 'data-qa', 'data-testid', 'data-field']
      .map((a) => el.getAttribute(a)).filter(Boolean);
  }

  function attrCandidates(raw) {
    const toks = norm(raw).split(' ').filter((t) => t && !/^\d+$/.test(t));
    const out = [];
    for (let i = 0; i < toks.length; i++) {
      if (toks.slice(0, i).every((t) => GENERIC_ATTR_TOKENS.has(t))) out.push(toks.slice(i).join(' '));
    }
    return out;
  }

  function isRequired(el, labelRaw) {
    return !!(el.required || el.getAttribute('aria-required') === 'true' || REQ_MARK.test(labelRaw || ''));
  }

  function isCombobox(el) {
    const role = (el.getAttribute('role') || '').toLowerCase();
    return role === 'combobox' || ['list', 'both'].includes(el.getAttribute('aria-autocomplete')) ||
      (['listbox', 'true'].includes(el.getAttribute('aria-haspopup')) && el.hasAttribute('aria-expanded'));
  }

  /** A plain text box that is really "type, then pick from a list" (e.g. Lever's location). */
  function looksLikeTypeahead(el) {
    let node = el.parentElement;
    for (let i = 0; node && i < 2; i++, node = node.parentElement) {
      if (node.querySelector('input[type=hidden][name^="selected" i], input[type=hidden][name$="_id" i]')) return true;
      if ([...node.children].some((ch) => ch !== el && (ch.getAttribute('role') === 'listbox' ||
        /(autocomplete|typeahead|suggestion|dropdown-results|search-results|results-list)/i.test(typeof ch.className === 'string' ? ch.className : '')))) return true;
    }
    return false;
  }

  /** Inputs that exist only for the site's code (react-select's hidden required input, etc.). */
  function isHelperInput(el) {
    if (el.getAttribute('aria-hidden') === 'true' || el.closest('[aria-hidden="true"]')) return true;
    if (el.tabIndex === -1 && el.type !== 'file') {
      const r = el.getBoundingClientRect();
      if (r.width <= 2 || r.height <= 2) return true;
    }
    return false;
  }

  // ---------- page readiness & safety ----------

  /** Wait for the page to load and stop changing, so its scripts are in control of the form. */
  async function settle(maxMs = 5000, quietMs = 500) {
    const deadline = Date.now() + maxMs;
    if (document.readyState !== 'complete') {
      await Promise.race([new Promise((r) => addEventListener('load', r, { once: true })), sleep(maxMs)]);
    }
    let last = Date.now();
    const mo = new MutationObserver(() => { last = Date.now(); });
    mo.observe(document.documentElement, { subtree: true, childList: true, attributes: true, characterData: true });
    while (Date.now() < deadline && Date.now() - last < quietMs) await sleep(100);
    mo.disconnect();
  }

  function blockSubmits() {
    const stop = (e) => { e.preventDefault(); e.stopImmediatePropagation(); };
    window.addEventListener('submit', stop, true);
    return () => window.removeEventListener('submit', stop, true);
  }

  // ---------- classification ----------

  function matchesAny(res, s) { return !!s && res.some((r) => r.test(s)); }

  function classify(ctrl) {
    const { el, kind, label, placeholder } = ctrl;
    const labelFull = norm(label);
    const labelCore = normCore(label);
    const attrs = kind === 'buttons' ? [] : attrStrings(el);
    const attrNorm = attrs.map(norm).join(' ');
    const everything = [labelFull, norm(placeholder), attrNorm].join(' | ');

    if (F.NEVER_FILL.some((r) => r.test(labelFull) || r.test(attrNorm))) {
      return { status: 'policy', reason: 'Sensitive question — left for you to answer.' };
    }

    // Yes/no questions
    const yn = F.FIELDS.filter((f) => f.kind === 'yesno' && matchesAny(f.question, labelFull) && !matchesAny(f.not || [], labelFull));
    if (yn.length > 1) return { status: 'warn', reason: 'Matches several eligibility questions — please answer yourself.' };
    if (yn.length === 1) {
      if (['radio', 'select', 'combo', 'buttons'].includes(kind)) return { key: yn[0].key, via: 'question' };
      return { status: 'warn', reason: `Free-text answer to "${yn[0].title}" — please answer yourself.` };
    }
    if (kind === 'radio' || kind === 'buttons') return { status: 'unknown' };

    if (kind === 'file') {
      const t = [labelFull, attrNorm].join(' ');
      if (/\bcover\b|\btranscript|\bportfolio|\bwriting sample|\bphoto|\bheadshot|\bcertificat|\bautofill\b/.test(t)) return { status: 'unknown' };
      if (/\b(resume|cv|curriculum vitae)\b/.test(t)) return { key: 'resume', via: 'label', strong: ['label', 'aria-labelledby', 'aria-label', 'group'].includes(ctrl.labelSrc) };
      return { status: 'unknown' };
    }

    const found = new Map();
    const add = (key, score) => { if (!found.has(key) || found.get(key) < score) found.set(key, score); };

    const acTokens = String(el.getAttribute('autocomplete') || '').toLowerCase().split(/\s+/).filter(Boolean);
    const ac = acTokens[acTokens.length - 1];
    if (ac && ac !== 'on' && ac !== 'off') {
      for (const f of F.FIELDS) if (f.ac && f.ac.includes(ac)) add(f.key, 100);
    }
    for (const f of F.FIELDS) {
      if (f.kind === 'text' && matchesAny(f.label || [], labelCore)) add(f.key, 80);
    }
    if (!labelCore && placeholder) {
      for (const f of F.FIELDS) if (f.kind === 'text' && matchesAny(f.label || [], normCore(placeholder))) add(f.key, 70);
    }
    // name / id attributes only when there is no visible label: the label is what the applicant reads.
    if (!labelCore) {
      for (const raw of attrs) {
        for (const cand of attrCandidates(raw)) {
          for (const f of F.FIELDS) if (f.kind === 'text' && matchesAny(f.attr || [], cand)) add(f.key, 60);
        }
      }
    }
    const type = (el.getAttribute('type') || '').toLowerCase();

    if (found.size === 0) return { status: 'unknown' };
    if (found.size > 1) {
      const names = [...found.keys()].map((k) => F.byKey[k].title).join(' / ');
      return { status: 'warn', reason: `Unclear which field this is (${names}) — please fill it yourself.` };
    }
    const key = [...found.keys()][0];

    if (F.PERSONAL_KEYS.has(key)) {
      const ctx = norm(sectionContext(el));
      if (F.OTHER_PERSON_CONTEXT.test(ctx) || F.OTHER_PERSON_CONTEXT.test(everything)) {
        return { status: 'skip', reason: 'Looks like this is about someone else (a reference, emergency contact, or past employer).' };
      }
    }
    if (type === 'email' && key !== 'email') return { status: 'warn', reason: 'Email-type box with a non-email label — please check.' };
    if (key === 'email' && kind === 'text' && type && !['email', 'text', ''].includes(type)) return { status: 'unknown' };
    return { key, via: 'match', score: found.get(key) };
  }

  // ---------- saved answers ----------

  const ANSWER_DEF = { key: '__answer', title: 'Saved answer', kind: 'text', multi: true };
  const getDef = (k) => (k === '__answer' ? ANSWER_DEF
    : /^(edu|job):/.test(k) ? { key: k, title: entryTitle(k), kind: 'text', multi: false } : F.byKey[k]);

  // ---------- repeating sections: education & work history ----------

  const ENTRY_NAMES = { school: 'school', degree: 'degree', major: 'field of study', startYear: 'start year', endYear: 'end year',
    company: 'company', title: 'job title', location: 'location' };
  function entryTitle(k) {
    const [type, field, idx] = k.split(':');
    return `${type === 'edu' ? 'Education' : 'Job'} #${+idx + 1} ${ENTRY_NAMES[field] || field}`;
  }

  /** Which kind of repeating section (education / job) this control sits in, and which field it is. */
  function entryContext(c) {
    if (c.kind === 'file' || c.kind === 'radio' || c.kind === 'buttons') return null;
    const labelCore = normCore(c.label);
    if (!labelCore) return null;
    let type = null;
    for (let a = c.el.parentElement, i = 0; a && i < 10 && !a.matches('form, body'); a = a.parentElement, i++) {
      const sig = norm((typeof a.className === 'string' ? a.className : '') + ' ' + (a.id || '') + ' ' + (a.getAttribute('data-automation-id') || ''));
      if (F.SECTION_HINT.edu.test(sig)) { type = 'edu'; break; }
      if (F.SECTION_HINT.job.test(sig)) { type = 'job'; break; }
    }
    if (!type) {
      const attrs = norm(attrStrings(c.el).join(' '));
      if (/\b(school|degree|discipline|educat\w*)\b/.test(attrs)) type = 'edu';
      else if (/\b(employ\w*|employer|experience)\b/.test(attrs)) type = 'job';
    }
    if (!type) {
      const ctx = norm(sectionContext(c.el));
      if (/\beducation\b/.test(ctx)) type = 'edu';
      else if (/\b(employment|work experience|work history|experience)\b/.test(ctx)) type = 'job';
    }
    if (!type) return null;
    const field = Object.keys(F.ENTRY_FIELDS[type]).find((f) => F.ENTRY_FIELDS[type][f].some((r) => r.test(labelCore)));
    return field ? { type, field } : null;
  }

  function entryList(profile, type) {
    const list = Array.isArray(profile[type === 'edu' ? 'education' : 'jobs']) ? profile[type === 'edu' ? 'education' : 'jobs'] : [];
    const cleaned = list.filter((e) => e && Object.values(e).some((v) => String(v || '').trim()));
    if (!cleaned.length) {
      // Older profiles: single most-recent school / current job.
      if (type === 'edu' && (profile.school || profile.degree || profile.major)) return [{ school: profile.school, degree: profile.degree, major: profile.major }];
      if (type === 'job' && (profile.currentCompany || profile.currentTitle)) return [{ company: profile.currentCompany, title: profile.currentTitle }];
    }
    return cleaned;
  }

  function entryValue(profile, ent) {
    const e = entryList(profile, ent.type)[ent.idx];
    return e && e[ent.field] != null ? String(e[ent.field]).trim() : '';
  }

  /** Click the section's "Add another" button until the form has as many entries as the profile. */
  async function addEntriesIfNeeded(profile) {
    for (const type of ['edu', 'job']) {
      const want = entryList(profile, type).length;
      for (let n = 0; n < 4; n++) {
        const ents = gatherControls(document).filter((c) => c.entry && c.entry.type === type);
        if (!ents.length) break;
        const first = type === 'edu' ? 'school' : 'company';
        const have = ents.filter((c) => c.entry.field === first).length;
        if (have >= want) break;
        const last = ents[ents.length - 1].el;
        // The first "Add another" button after this section's last field, with no other field in between.
        const all = gatherControls(document);
        const after = (a, b) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
        const btn = [...document.querySelectorAll('button, [role=button], a')]
          .filter((b) => isVisible(b) && after(last, b) &&
            /^\+?\s*add (another|more|an?)?\s*(education|school|degree|employment|experience|position|job|role)?$/i.test((b.textContent || b.getAttribute('aria-label') || '').trim()))
          .find((b) => !all.some((c) => after(last, c.el) && after(c.el, b)));
        if (!btn) break;
        clickLikeUser(btn);
        await settle(2500, 300);
      }
    }
  }

  const COMPANY_TOKEN = 'xcompanyx';

  /** The hiring company's short name, from the URL of the application. */
  function companySlug(url) {
    let u;
    try { u = new URL(url || location.href); } catch (_) { return ''; }
    const h = u.hostname.toLowerCase(), seg = u.pathname.split('/').filter(Boolean);
    const first = (seg[0] || '').toLowerCase();
    let m;
    if (/(^|\.)greenhouse\.io$|(^|\.)lever\.co$|(^|\.)ashbyhq\.com$|(^|\.)jobvite\.com$|(^|\.)smartrecruiters\.com$|(^|\.)workable\.com$/.test(h)) return norm(first);
    if ((m = h.match(/^([a-z0-9-]+)\.wd\d+\.myworkdayjobs\.com$/))) return norm(m[1]);
    if ((m = h.match(/^([a-z0-9-]+)\.(bamboohr|recruitee|breezy|teamtailor|rippling-ats)\.com$/))) return norm(m[1]);
    if ((m = h.match(/^(?:careers-|jobs-)?([a-z0-9-]+?)(?:-careers)?\.icims\.com$/))) return norm(m[1]);
    const parts = h.split('.').filter((p) => !['www', 'careers', 'jobs', 'apply', 'job', 'boards', 'join', 'work'].includes(p));
    return parts.length >= 2 ? norm(parts[parts.length - 2]) : '';
  }

  /** Normalized question with the company's name swapped for a placeholder, so it matches at other companies. */
  function questionKey(label, company) {
    let q = norm(label);
    if (company && company.length >= 3) {
      const variants = new Set([company, company.replace(/ /g, '')]);
      for (const v of variants) q = (' ' + q + ' ').split(' ' + v + ' ').join(' ' + COMPANY_TOKEN + ' ').trim();
      q = q.replace(new RegExp(`\\b${company.replace(/ /g, '')}(s)?\\b`, 'g'), COMPANY_TOKEN);
    }
    return q;
  }

  let currentCompany = '';

  function findAnswer(c, profile) {
    const list = profile._answers || [];
    if (!c.label || !list.length) return null;
    const q = questionKey(c.label, currentCompany);
    const hit = list.find((e) => e.q === q);
    if (!hit || hit.a == null || hit.a === '') return null;
    // A written answer to a company-specific question ("Why do you want to join X?") is never reused.
    if (q.includes(COMPANY_TOKEN) && (c.kind === 'text' || c.kind === 'textarea')) return null;
    return hit.a;
  }

  // ---------- values ----------

  function profileValue(profile, key) {
    const v = profile[key];
    if (key === 'fullName' && !v && profile.firstName && profile.lastName) return `${profile.firstName} ${profile.lastName}`.trim();
    if (key === 'location' && !v && profile.city) return [profile.city, profile.state].filter(Boolean).join(', ');
    if (!v && ['school', 'degree', 'major'].includes(key)) { const e = entryList(profile, 'edu')[0]; return e && e[key] ? String(e[key]).trim() : ''; }
    if (!v && (key === 'currentCompany' || key === 'currentTitle')) {
      const j = entryList(profile, 'job')[0];
      if (j && !j.endYear) return String(j[key === 'currentCompany' ? 'company' : 'title'] || '').trim();
    }
    return v == null ? '' : String(v).trim();
  }

  function isPlaceholderOption(opt) {
    if (!opt) return true;
    const t = norm(opt.text);
    return opt.value === '' || !t || /^(select|choose|please|pick|none selected)/.test(t) || /^-+$/.test(opt.text.trim());
  }

  function yesNoOf(text) {
    const t = norm(text);
    if (/^(yes|y|true)\b/.test(t)) return 'yes';
    if (/^(no|n|false)\b/.test(t)) return 'no';
    return null;
  }

  function myCountries(profile) {
    return String(profile.authCountries || '').split(/[,;\n]/).map(F.canonicalCountry).filter(Boolean);
  }

  /**
   * Work-authorization / sponsorship answers are only true for particular countries.
   * Returns a reason to NOT answer, or null if the profile answer applies to this question.
   */
  function countryGuard(key, question, profile) {
    if (key !== 'workAuthorized' && key !== 'needsSponsorship') return null;
    const q = norm(question);
    const mine = myCountries(profile);
    if (!mine.length) return 'Depends on the country — add "Countries the eligibility answers apply to" in your profile.';
    const mentioned = F.countriesMentioned(q);
    if (mentioned.length) {
      if (mentioned.some((c) => !mine.includes(c))) return `Asks about ${mentioned.join(', ')}, which isn't in your profile's country list — please answer.`;
      return null;
    }
    // "...remain in your current location" / "...where you currently live": about where the applicant lives.
    if (/\b(your current (location|country)|where you (currently )?(live|reside|are (currently )?(located|based))|country of residence)\b/.test(q)) {
      if (profile.country && mine.includes(F.canonicalCountry(profile.country))) return null;
      return 'Asks about where you live; set your Country in the profile (and include it in your eligibility countries).';
    }
    // "...in the country of this job" (or no place at all): depends on the job's location.
    if (String(profile.authOnlyApplyHere || '').toLowerCase() === 'yes') return null;
    return `Depends on where this job is. Your profile's answer covers ${mine.join(', ')} — answer it yourself, or tick "I only apply to jobs in these countries" in your profile.`;
  }

  /** "The University of Texas at Austin" == "University of Texas - Austin" == "University of Texas, Austin". */
  function schoolNorm(t) {
    return norm(String(t).replace(/\s+(at|-|–|—)\s+/gi, ' ').replace(/,/g, ' ')).replace(/^the /, '');
  }

  /** Choose exactly one option text for a profile value. `texts` are the visible option labels. */
  function pickOption(texts, key, value, profile) {
    let hits;
    if (getDef(key).kind === 'yesno') {
      hits = texts.map((t, i) => [t, i]).filter(([t]) => yesNoOf(t) === value);
    } else {
      const aliases = new Set(F.aliasesFor(/^edu:degree:/.test(key) ? 'degree' : key, value));
      const isSchool = /(^|:)school(:|$)/.test(key);
      hits = texts.map((t, i) => [t, i]).filter(([t]) => {
        if (aliases.has(norm(t))) return true;
        if (isSchool && schoolNorm(t) === schoolNorm(value)) return true;
        if (key === 'country') {
          // Phone-style country lists: "United States +1" / "United States (+1)".
          const m = t.match(/\(?\+\s?(\d{1,4})\)?\s*$/);
          if (!m) return false;
          if (!aliases.has(norm(t.slice(0, m.index)))) return false;
          const phone = String(profile.phone || '').trim();
          return !phone.startsWith('+') || digits(phone).startsWith(m[1]);
        }
        return false;
      });
    }
    if (hits.length === 1) return { index: hits[0][1], text: hits[0][0] };
    if (hits.length > 1) return { reason: `Several options match "${value}" — please choose.` };
    return { reason: `No option exactly matching "${value}" — please choose.` };
  }

  function valuesEqual(key, actual, intended) {
    if (actual === intended) return true;
    if (key === 'phone') {
      const a = digits(actual), b = digits(intended);
      return a.length >= 7 && (a === b || b.endsWith(a) || a.endsWith(b));
    }
    return norm(actual) === norm(intended) && norm(actual) !== '';
  }

  // ---------- writing ----------

  function rawSet(el, value) {
    const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype
      : el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
  }

  function setNativeValue(el, value) {
    try { el.focus({ preventScroll: true }); } catch (_) {}
    el.dispatchEvent(new KeyboardEvent('keydown', { bubbles: true }));
    rawSet(el, value);
    el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: value }));
    el.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
    try { el.blur(); } catch (_) {}
    el.dispatchEvent(new FocusEvent('focusout', { bubbles: true }));
  }

  function key(el, k, code) {
    el.dispatchEvent(new KeyboardEvent('keydown', { key: k, code: k, keyCode: code, which: code, bubbles: true, cancelable: true }));
  }

  function clickLikeUser(el) {
    const o = { bubbles: true, cancelable: true, button: 0, view: window };
    el.dispatchEvent(new PointerEvent('pointerdown', o));
    el.dispatchEvent(new MouseEvent('mousedown', o));
    el.dispatchEvent(new PointerEvent('pointerup', o));
    el.dispatchEvent(new MouseEvent('mouseup', o));
    el.click();
  }

  function b64ToBytes(b64) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return bytes;
  }

  // ---------- custom dropdowns (react-select & co.) ----------

  const CONTROL_SEL = 'input:not([type=hidden]), select, textarea, [role=combobox]';

  /** The dropdown's own box: the largest ancestor holding only this control and not its label. */
  function comboContainer(el) {
    const labels = [...(el.labels || [])];
    const lb = el.getAttribute('aria-labelledby');
    if (lb) lb.split(/\s+/).forEach((id) => { const n = document.getElementById(id); if (n) labels.push(n); });
    let best = el;
    for (let a = el.parentElement, i = 0; a && i < 8 && !a.matches('form, body'); a = a.parentElement, i++) {
      if (a.querySelectorAll(CONTROL_SEL).length > 1 || labels.some((l) => a.contains(l))) break;
      best = a;
    }
    return best;
  }

  /** Visible text of the box, without screen-reader-only announcements ("option No, selected"). */
  function shownText(node) {
    if (!node) return '';
    let out = '';
    const walk = (n) => {
      if (n.nodeType === 3) { out += n.textContent; return; }
      if (n.nodeType !== 1) return;
      if (n.matches('input, select, textarea, script, style, svg, [aria-live], [role=log], [role=status], [role=listbox], [role=option], [aria-hidden="true"]')) return;
      const st = getComputedStyle(n);
      if (st.display === 'none' || st.visibility === 'hidden') return;
      const r = n.getBoundingClientRect();
      if (r.width <= 1 && r.height <= 1) return; // visually-hidden helper text
      for (const c of n.childNodes) walk(c);
      out += ' ';
    };
    walk(node);
    return out.replace(/\s+/g, ' ').trim();
  }

  function comboShownValue(c) {
    let t = shownText(comboContainer(c.el));
    // A label or placeholder drawn inside the box is not a chosen value.
    for (const lab of [c.label, c.placeholder]) if (lab && lab.trim()) t = t.split(lab.replace(/[*✱∗⁎＊✲✳†]/g, '').trim()).join(' ');
    t = t.replace(/[*✱∗⁎＊✲✳†]/g, ' ').replace(/\s+/g, ' ').trim();
    return t.replace(/^(select|choose|search|type|start typing)\b.*$/i, '').replace(/^[*✱∗⁎＊✲✳†\s]+$/, '').trim();
  }

  /** Options that belong to THIS dropdown: its aria-controls list, else options that appeared when it opened. */
  function visibleOptions(el, before) {
    const root = el.getRootNode().getElementById ? el.getRootNode() : document;
    const ids = (el.getAttribute('aria-controls') || el.getAttribute('aria-owns') || '').split(/\s+/).filter(Boolean);
    const scope = ids.map((id) => root.getElementById(id)).filter(Boolean);
    let opts = scope.flatMap((s) => [...s.querySelectorAll('[role=option]')]);
    if (!opts.length) opts = [...document.querySelectorAll('[role=option]')].filter((o) => !before.has(o));
    return opts.filter((o) => isVisible(o) && o.getAttribute('aria-disabled') !== 'true');
  }

  async function waitFor(fn, ms) {
    const end = Date.now() + ms;
    for (;;) { const v = fn(); if (v || Date.now() > end) return v; await sleep(80); }
  }

  async function fillCombo(c, k, value, profile) {
    const el = c.el;
    const close = () => { key(el, 'Escape', 27); try { el.blur(); } catch (_) {} };
    const before = new Set([...document.querySelectorAll('[role=option]')].filter(isVisible));
    try { el.focus({ preventScroll: true }); } catch (_) {}
    clickLikeUser(el);
    key(el, 'ArrowDown', 40);
    let opts = await waitFor(() => { const o = visibleOptions(el, before); return o.length ? o : null; }, 1500);
    let typed = false;
    if (!opts && getDef(k).kind !== 'yesno') {
      // Search-style dropdown: type the value and see if an exact option appears.
      typed = true;
      rawSet(el, value);
      el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: value }));
      opts = await waitFor(() => { const o = visibleOptions(el, before); return o.length ? o : null; }, 3000);
    }
    const undoTyping = () => { if (typed) { rawSet(el, ''); el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'deleteContentBackward' })); } };
    if (!opts) { undoTyping(); close(); return { reason: `Couldn't open the options list — please choose "${value}" yourself.` }; }
    let pick = pickOption(opts.map((o) => textOf(o) || o.textContent.trim()), k, value, profile);
    if (pick.index == null && !typed && getDef(k).kind !== 'yesno') {
      // Long lists (schools) only show the first few options until you type.
      typed = true;
      typeLikeUser(el, /(^|:)school(:|$)/.test(k) ? String(value).replace(/^the\s+/i, '').split(/\s+(?:at|-|–|—)\s+|,/i)[0] : value);
      await sleep(300);
      opts = await waitFor(() => { const o = visibleOptions(el, before); return o.length ? o : null; }, 4000);
      if (opts) {
        await sleep(400);
        opts = visibleOptions(el, before);
        pick = pickOption(opts.map((o) => textOf(o) || o.textContent.trim()), k, value, profile);
      }
    }
    if (!opts || pick.index == null) { undoTyping(); close(); return { reason: pick.reason || `No option exactly matching "${value}" — please choose.` }; }
    const target = opts[pick.index];
    clickLikeUser(target);
    await sleep(250);
    if (el.getAttribute('aria-expanded') === 'true') close();
    return { text: pick.text };
  }

  // ---------- place search boxes ("Austin, Texas, United States") ----------

  /** Type text one character at a time, as a person would, so search-as-you-type boxes react. */
  function typeLikeUser(el, text) {
    try { el.focus({ preventScroll: true }); } catch (_) {}
    rawSet(el, '');
    el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'deleteContentBackward' }));
    for (const ch of text) {
      el.dispatchEvent(new KeyboardEvent('keydown', { key: ch, bubbles: true, cancelable: true }));
      rawSet(el, el.value + ch);
      el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: ch }));
      el.dispatchEvent(new KeyboardEvent('keyup', { key: ch, bubbles: true }));
    }
  }

  function clearTyped(el) {
    rawSet(el, '');
    el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'deleteContentBackward' }));
    el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', keyCode: 27, bubbles: true }));
  }

  /** Where this place to search for: city, state, country from the profile (or parsed from "City, ST"). */
  function placeOf(profile) {
    let city = String(profile.city || '').trim(), state = String(profile.state || '').trim();
    if (!city && profile.location) {
      const parts = String(profile.location).split(',').map((x) => x.trim());
      city = parts[0] || ''; if (!state) state = parts[1] || '';
    }
    return { city, state, country: String(profile.country || '').trim() };
  }

  /** Does a suggestion like "Austin, Texas, United States" or "Austin, TX, USA" mean exactly this place? */
  function placeMatches(text, place) {
    const parts = String(text).split(',').map((x) => norm(x)).filter(Boolean);
    if (!parts.length || parts[0] !== norm(place.city)) return false;
    const rest = parts.slice(1);
    if (place.state) {
      const st = new Set(F.aliasesFor('state', place.state));
      if (!rest.some((r) => st.has(r))) return false;
    }
    const myCountry = place.country ? F.canonicalCountry(place.country) : '';
    for (const r of rest) {
      const c = F.canonicalCountry(r);
      const isCountry = F.COUNTRY_ALIASES.some((g) => g.includes(r));
      if (isCountry && myCountry && c !== myCountry) return false;
    }
    return true;
  }

  function placeOptions(el, before) {
    const opts = visibleOptions(el, before);
    if (opts.length) return opts;
    const scope = el.closest('li, [class*=field], [class*=question]') || (el.parentElement && el.parentElement.parentElement);
    if (!scope) return [];
    return [...scope.querySelectorAll('[class*=dropdown-results] > *, [class*=dropdown-location], [class*=suggestion], [class*=result-item]')]
      .filter((o) => isVisible(o) && !before.has(o) && textOf(o));
  }

  async function fillPlace(c, profile) {
    const el = c.el;
    const place = placeOf(profile);
    if (!place.city) return { reason: 'Set your City in the profile so this can be searched.' };
    const before = new Set([...document.querySelectorAll('[role=option], [class*=dropdown-results] > *')].filter(isVisible));
    for (const query of [place.city, place.state ? `${place.city}, ${place.state}` : null].filter(Boolean)) {
      typeLikeUser(el, query);
      let opts = await waitFor(() => { const o = placeOptions(el, before); return o.length ? o : null; }, 5000);
      if (!opts) continue;
      await sleep(400); // let the list finish updating for the full query
      opts = placeOptions(el, before);
      const hits = opts.filter((o) => placeMatches(textOf(o) || o.textContent, place));
      if (hits.length === 1) {
        const label = (textOf(hits[0]) || hits[0].textContent).trim();
        clickLikeUser(hits[0]);
        await sleep(300);
        try { el.blur(); } catch (_) {}
        return { text: label };
      }
      if (hits.length > 1) { clearTyped(el); return { reason: `Several places match ${place.city} — please pick yours.` }; }
    }
    clearTyped(el);
    try { el.blur(); } catch (_) {}
    return { reason: `No suggestion matched ${[place.city, place.state, place.country].filter(Boolean).join(', ')} — please pick your location.` };
  }

  /** The value a place box shows after choosing (text box value, or the dropdown's displayed value). */
  function placeShown(c) {
    return c.kind === 'combo' ? (comboShownValue(c) || c.el.value) : c.el.value;
  }

  // ---------- Yes/No button pairs (Ashby & co.) ----------

  function buttonPairs(doc) {
    const btns = [...doc.querySelectorAll('button, [role=button]')].filter((b) => yesNoOf(textOf(b) || b.textContent) && /^(yes|no)$/.test(norm(b.textContent)) && isVisible(b));
    const byParent = new Map();
    for (const b of btns) { const p = b.parentElement; if (!byParent.has(p)) byParent.set(p, []); byParent.get(p).push(b); }
    const out = [];
    for (const [p, list] of byParent) {
      const all = [...p.querySelectorAll('button, [role=button]')];
      if (list.length === 2 && all.length === 2 && new Set(list.map((b) => norm(b.textContent))).size === 2) out.push(list);
    }
    return out;
  }

  function pairSelected(btns) {
    const sel = btns.filter((b) => b.getAttribute('aria-pressed') === 'true' || b.getAttribute('aria-checked') === 'true' ||
      b.getAttribute('data-state') === 'on' || /(^|[\s_-])(active|selected|checked|isSelected|is-selected)([\s_-]|$)/i.test(b.className || ''));
    return sel.length === 1 ? sel[0] : null;
  }

  // ---------- main ----------

  let lastRun = null;

  function gatherControls(doc) {
    const raw = allControls(doc);
    const controls = [];
    const radioGroups = new Map();
    for (const el of raw) {
      if (el.disabled) continue;
      const tag = el.tagName.toLowerCase();
      const type = (el.getAttribute('type') || '').toLowerCase();
      if (tag === 'input' && type === 'radio') {
        if (!isVisible(el) && !(el.labels && [...el.labels].some(isVisible))) continue;
        const gk = (el.form ? 'f' : 'd') + ':' + (el.name || ('__' + Math.random()));
        if (!radioGroups.has(gk)) radioGroups.set(gk, []);
        radioGroups.get(gk).push(el);
        continue;
      }
      if (tag === 'input' && type === 'file') { controls.push({ el, kind: 'file' }); continue; }
      if (el.readOnly && !isCombobox(el)) continue;
      if (!isVisible(el) || isHelperInput(el)) continue;
      if (tag === 'select') controls.push({ el, kind: 'select' });
      else if (tag === 'textarea') controls.push({ el, kind: 'textarea' });
      else if (tag === 'input' && TEXT_TYPES.has(type)) controls.push({ el, kind: isCombobox(el) ? 'combo' : 'text' });
    }
    for (const radios of radioGroups.values()) controls.push({ el: radios[0], els: radios, kind: 'radio' });
    for (const btns of buttonPairs(doc)) controls.push({ el: btns[0], els: btns, kind: 'buttons' });
    controls.sort((a, b) => (a.el.compareDocumentPosition(b.el) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
    for (const c of controls) {
      if (c.kind === 'radio' || c.kind === 'buttons') { c.label = groupQuestion(c.els); c.placeholder = ''; c.labelSrc = 'group'; }
      else {
        const l = ownLabel(c.el);
        c.labelEl = c.el.labels && c.el.labels[0];
        c.label = l.text;
        c.labelSrc = l.src;
        c.placeholder = c.el.getAttribute('placeholder') || '';
      }
      if (c.kind === 'radio' || c.kind === 'buttons') {
        // Required can be marked by an asterisk, the inputs, or a "required" style on the question label.
        const box = c.els[0].parentElement && c.els[0].parentElement.parentElement;
        c.required = c.els.some((r) => r.required || r.getAttribute('aria-required') === 'true') || REQ_MARK.test(c.label) ||
          !!c.els.requiredHint || !!(box && box.querySelector('[required], [aria-required="true"]')) || questionMarkedRequired(c);
      } else {
        c.required = isRequired(c.el, c.label) || /required/i.test(c.labelEl && typeof c.labelEl.className === 'string' ? c.labelEl.className : '');
      }
      c.entry = entryContext(c);
      c.display = (c.label || c.placeholder || c.el.getAttribute('name') || '(unlabeled field)')
        .replace(/[*✱∗⁎＊✲✳†]/g, '').replace(/\s+/g, ' ').trim().slice(0, 90);
    }
    const seen = {};
    for (const c of controls) {
      if (!c.entry) continue;
      const k = c.entry.type + ':' + c.entry.field;
      c.entry.idx = seen[k] = (seen[k] == null ? 0 : seen[k] + 1);
    }
    return controls;
  }

  function isEmpty(c) {
    if (c.kind === 'radio') return !c.els.some((r) => r.checked);
    if (c.kind === 'buttons') return !pairSelected(c.els);
    if (c.kind === 'select') return c.el.selectedIndex < 0 || isPlaceholderOption(c.el.options[c.el.selectedIndex]);
    if (c.kind === 'file') return !(c.el.files && c.el.files.length);
    if (c.kind === 'combo') return !c.el.value.trim() && !comboShownValue(c);
    return !c.el.value.trim();
  }

  function currentText(c) {
    if (c.kind === 'select') return c.el.options[c.el.selectedIndex].text;
    if (c.kind === 'radio') return radioOptionText(c.els.find((r) => r.checked));
    if (c.kind === 'buttons') return textOf(pairSelected(c.els));
    if (c.kind === 'combo') return comboShownValue(c) || c.el.value;
    return c.el.value;
  }

  /** The area of the page that belongs to this upload box (used to see the site show the file name). */
  function uploadArea(el) {
    const g = el.closest('[role=group], fieldset, li, [class*=field], [class*=upload]');
    if (g && g.querySelectorAll('input[type=file]').length === 1) return g;
    let n = el.parentElement;
    for (let i = 0; n && i < 4; i++) {
      if (n.parentElement && n.parentElement.querySelectorAll('input[type=file]').length > 1) return n;
      n = n.parentElement;
    }
    return n || el.parentElement;
  }

  function fileShown(c, name) {
    if (isVisible(c.el) && c.el.files && c.el.files[0] && c.el.files[0].name === name) return true; // native box shows it
    const area = c.area && c.area.isConnected ? c.area : null;
    if (!area) return false;
    const shown = norm(area.innerText || '');
    const base = norm(name.replace(/\.[a-z0-9]+$/i, ''));
    return shown.includes(base);
  }

  async function attachResume(c, resumeFile) {
    c.area = uploadArea(c.el);
    for (let attempt = 0; attempt < 3; attempt++) {
      const el = c.el.isConnected ? c.el : null;
      if (!el) break;
      const file = new File([b64ToBytes(resumeFile.data)], resumeFile.name, { type: resumeFile.type || 'application/pdf' });
      const dt = new DataTransfer();
      dt.items.add(file);
      el.files = dt.files;
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
      if (await waitFor(() => fileShown(c, resumeFile.name), 2500)) return true;
    }
    return fileShown(c, resumeFile.name);
  }

  async function run(profile, resumeFile, opts = {}) {
    clearUi();
    const unblock = blockSubmits();
    try {
      if (opts.settle !== false) await settle(opts.settleMs || 5000);
      const items = [];
      const askable = [];
      currentCompany = opts.company != null ? norm(opts.company) : companySlug();
      const usedKeys = new Map();
      const push = (c, status, message, extra = {}) => items.push({ ctrl: c, status, message, title: c.display, required: c.required, ...extra });

      // ---- 1. resume upload first: some sites (Lever, Ashby) read it and fill fields themselves ----
      let controls = gatherControls(document);
      const resumeBoxes = controls.map((c) => [c, c.kind === 'file' ? classify(c) : {}]).filter(([, cls]) => cls.key === 'resume');
      resumeBoxes.sort((a, b) => (b[1].strong ? 1 : 0) - (a[1].strong ? 1 : 0));
      const handledFiles = new Set();
      if (resumeBoxes.length) {
        const [c] = resumeBoxes[0];
        handledFiles.add(c.el);
        resumeBoxes.slice(1).forEach(([o]) => handledFiles.add(o.el));
        if (!resumeFile || !resumeFile.data) push(c, 'warn', 'Resume upload — no resume file saved in your profile.');
        else if (!isEmpty(c)) push(c, 'skip', 'A file is already attached — left unchanged.');
        else if (await attachResume(c, resumeFile)) push(c, 'filled', `Attached ${resumeFile.name}`, { key: 'resume', confirmed: true });
        else push(c, 'warn', `Couldn't confirm the site accepted your resume — please attach ${resumeFile.name} yourself.`);
        usedKeys.set('resume', c);
        if (opts.settle !== false) await settle(6000, 800); // let the site finish reading the resume
        controls = gatherControls(document);
      }

      // ---- 2. make room for every education / job entry in the profile ----
      await addEntriesIfNeeded(profile);
      controls = gatherControls(document);

      // ---- 3. everything else ----
      for (const c of controls) {
        if (c.kind === 'file' && [...handledFiles].includes(c.el)) continue;
        let cls = classify(c);
        let k = cls.key;
        let value;
        if (c.entry && cls.status !== 'policy') {
          k = `${c.entry.type}:${c.entry.field}:${c.entry.idx}`;
          value = entryValue(profile, c.entry);
          if (!value) {
            if (c.required && isEmpty(c)) push(c, 'warn', `Required — ${entryTitle(k)} is empty in your profile.`);
            continue;
          }
          cls = { key: k };
        }
        if (!k) {
          if (cls.status !== 'unknown') { push(c, cls.status, cls.reason); continue; }
          if (c.label && normCore(c.label).length >= 3 && c.kind !== 'file') askable.push(c);
          const saved = findAnswer(c, profile);
          if (saved == null) {
            if (c.required && isEmpty(c)) push(c, 'warn', 'Required — not in your profile yet. Answer it, then click "Remember my answers" to reuse it next time.', { ask: true });
            continue;
          }
          k = '__answer';
          value = String(saved);
        }
        const def = getDef(k);
        c.key = k;
        if (k === 'resume') { push(c, 'skip', 'Another resume box on this page was used.'); continue; }
        if (!def.multi && usedKeys.has(k)) {
          push(c, 'warn', `Also looks like "${def.title}", which was already filled above — please check this one yourself.`);
          continue;
        }

        if (k === '__answer' || /^(edu|job):/.test(k)) {
          // value already set (answer bank / education & work-history entry)
        } else if (def.kind === 'yesno') {
          value = String(profile[k] || '').toLowerCase();
          if (value !== 'yes' && value !== 'no') { push(c, 'warn', `"${def.title}" isn't answered in your profile.`); continue; }
          const g = countryGuard(k, c.label, profile);
          if (g) { push(c, 'warn', g); continue; }
        } else {
          value = profileValue(profile, k);
          if (!value) {
            if (c.required && isEmpty(c)) push(c, 'warn', `Required — "${def.title}" is empty in your profile.`);
            continue;
          }
        }

        if (!isEmpty(c)) {
          const cur = currentText(c);
          const same = def.kind === 'yesno' ? yesNoOf(cur) === value : valuesEqual(k, cur, value) ||
            (c.kind !== 'text' && c.kind !== 'textarea' && F.aliasesFor(k, value).includes(norm(cur)));
          usedKeys.set(k, c);
          if (same) push(c, 'filled', `Already correct: ${cur}`, { key: k, already: true });
          else push(c, 'skip', `Already had "${cur}" — left unchanged (your ${k === '__answer' ? 'saved answer' : 'profile'} says "${value}").`);
          continue;
        }

        const isPlaceKey = k === 'location' || k === 'city';
        if (isPlaceKey && (c.kind === 'combo' || (c.kind === 'text' && looksLikeTypeahead(c.el)))) {
          const r = await fillPlace(c, profile);
          if (!r.text) { push(c, 'warn', r.reason); continue; }
          usedKeys.set(k, c);
          push(c, 'filled', r.text, { key: k, intended: r.text, place: true });
          continue;
        }

        if (c.kind === 'text' || c.kind === 'textarea') {
          const el = c.el;
          if (looksLikeTypeahead(el)) { push(c, 'warn', `Search-as-you-type field — type "${value}" and pick from the list.`); continue; }
          if (el.maxLength > 0 && value.length > el.maxLength) { push(c, 'warn', `Your value is longer than this box allows (${el.maxLength} chars).`); continue; }
          const type = (el.getAttribute('type') || '').toLowerCase();
          if (type === 'number' && !/^-?\d+(\.\d+)?$/.test(value)) { push(c, 'warn', 'Numbers-only box — please fill in.'); continue; }
          if (type === 'url' && !/^https?:\/\//i.test(value)) value = 'https://' + value;
          c.prev = el.value;
          setNativeValue(el, value);
          usedKeys.set(k, c);
          push(c, 'filled', fromBank(k, value), { key: k, intended: value });
        } else if (c.kind === 'select') {
          const opts2 = [...c.el.options].filter((o) => !o.disabled && !isPlaceholderOption(o));
          const pick = pickOption(opts2.map((o) => o.text.trim()), k, value, profile);
          if (pick.index == null) { push(c, 'warn', pick.reason); continue; }
          const opt = opts2[pick.index];
          c.prev = c.el.value;
          setNativeValue(c.el, opt.value);
          usedKeys.set(k, c);
          push(c, 'filled', fromBank(k, opt.text.trim()), { key: k, intended: opt.value });
        } else if (c.kind === 'combo') {
          const r = await fillCombo(c, k, value, profile);
          if (!r.text) { push(c, 'warn', r.reason); continue; }
          usedKeys.set(k, c);
          push(c, 'filled', fromBank(k, r.text), { key: k, intended: r.text });
        } else if (c.kind === 'radio' || c.kind === 'buttons') {
          const texts = c.kind === 'radio' ? c.els.map(radioOptionText) : c.els.map((b) => textOf(b) || b.textContent);
          const pick = pickOption(texts, k, value, profile);
          if (pick.index == null) { push(c, 'warn', pick.reason); continue; }
          const target = c.els[pick.index];
          if (c.kind === 'radio') {
            target.click();
            if (!target.checked) { target.checked = true; target.dispatchEvent(new Event('change', { bubbles: true })); }
          } else {
            clickLikeUser(target);
          }
          usedKeys.set(k, c);
          push(c, 'filled', fromBank(k, pick.text), { key: k, intended: target });
        }
      }

      // ---- 3. verification: let the page re-render, then re-read every value ----
      await sleep(opts.verifyDelay ?? 600);
      for (const it of items) {
        if (it.status !== 'filled' || it.already) continue;
        const c = it.ctrl;
        let ok = false, actual = '';
        if (it.place) {
          // The box must show the chosen place (city at least), and a hidden "selected" field, if any, must be set.
          actual = placeShown(c);
          const sel = c.el.parentElement && c.el.parentElement.querySelector('input[type=hidden][name^="selected" i]');
          ok = norm(actual).startsWith(norm(it.intended.split(',')[0])) && (!sel || !!sel.value);
        } else if (c.kind === 'file') { ok = fileShown(c, it.message.replace(/^Attached /, '')); actual = ok ? 'attached' : 'not shown'; }
        else if (c.kind === 'radio') { ok = it.intended.checked && it.intended.isConnected; actual = ok ? 'selected' : 'not selected'; }
        else if (c.kind === 'buttons') {
          const sel = pairSelected(c.els);
          // Some button groups don't expose which is selected; then we can't confirm it.
          ok = sel === it.intended; actual = sel ? textOf(sel) : 'nothing visibly selected';
        } else if (c.kind === 'select') { actual = c.el.selectedIndex >= 0 ? c.el.options[c.el.selectedIndex].text : ''; ok = c.el.value === it.intended; }
        else if (c.kind === 'combo') {
          // Some boxes show only part of the chosen option (a phone-code picker shows "+1" for "United States +1").
          actual = comboShownValue(c);
          const a = norm(actual), want = norm(it.intended);
          ok = !!a && (a === want || a.startsWith(want) || (` ${want} `).includes(` ${a} `));
        }
        else { actual = c.el.value; ok = c.el.isConnected && valuesEqual(it.key, actual, it.intended); }
        if (!ok) {
          it.status = 'warn';
          it.message = c.kind === 'buttons'
            ? `Clicked "${textOf(it.intended)}" but couldn't confirm the page registered it — please check.`
            : `The page didn't keep the value (now shows "${actual}") — please check.`;
        }
      }

      const reported = new Set(items.map((i) => i.ctrl));
      for (const c of gatherControls(document)) {
        if ([...reported].some((r) => r.el === c.el)) continue;
        if (c.required && isEmpty(c) && !(c.kind === 'file' && handledFiles.has(c.el))) {
          items.push({ ctrl: c, status: 'warn', title: c.display, message: 'Required and still empty.', required: true });
        }
      }

      lastRun = items;
      lastAskable = askable;
      if (opts.ui !== false) renderPanel(items);
      return summarize(items);
    } finally {
      unblock();
    }
  }

  function fromBank(k, text) { return k === '__answer' ? `From your saved answers: ${text}` : text; }

  let lastAskable = [];

  /**
   * Save the answers the user typed/picked for questions the profile doesn't cover, so the same
   * question is answered automatically on later applications.
   */
  async function remember() {
    const entries = [], skipped = [];
    for (const c of lastAskable) {
      if (!c.el.isConnected || isEmpty(c)) continue;
      const a = String(currentText(c) || '').trim();
      if (!a) continue;
      const q = questionKey(c.label, currentCompany);
      if (q.includes(COMPANY_TOKEN) && (c.kind === 'text' || c.kind === 'textarea')) { skipped.push(c.display); continue; }
      entries.push({ q, a, kind: c.kind, label: c.display.replace(new RegExp(currentCompany, 'ig'), '[company]'), saved: Date.now() });
    }
    if (typeof chrome !== 'undefined' && chrome.storage && chrome.storage.local) {
      const { answers = [] } = await chrome.storage.local.get('answers');
      const byQ = new Map(answers.map((e) => [e.q, e]));
      for (const e of entries) byQ.set(e.q, e);
      await chrome.storage.local.set({ answers: [...byQ.values()] });
    }
    return { saved: entries.length, entries, skipped };
  }

  function summarize(items) {
    return {
      url: location.href,
      frame: window === window.top ? 'top' : 'iframe',
      filled: items.filter((i) => i.status === 'filled').length,
      warn: items.filter((i) => i.status === 'warn').length,
      skipped: items.filter((i) => i.status === 'skip' || i.status === 'policy').length,
      items: items.map((i) => ({ status: i.status, title: i.title, message: i.message, key: i.key || null, required: !!i.required })),
    };
  }

  function undo() {
    if (!lastRun) return 0;
    let n = 0;
    for (const it of lastRun) {
      if (it.status !== 'filled' || it.already) continue;
      const c = it.ctrl;
      if (c.kind === 'radio') { it.intended.checked = false; it.intended.dispatchEvent(new Event('change', { bubbles: true })); }
      else if (c.kind === 'file') { if (c.el.isConnected) { c.el.files = new DataTransfer().files; c.el.dispatchEvent(new Event('change', { bubbles: true })); } }
      else if (c.kind === 'text' || c.kind === 'textarea' || c.kind === 'select') setNativeValue(c.el, c.prev || '');
      else continue; // custom dropdowns / button answers: can't be reliably cleared, leave as chosen
      n++;
    }
    clearUi();
    lastRun = null;
    return n;
  }

  // ---------- UI ----------

  const outlined = [];
  function outline(c, color) {
    let target = c.el;
    if (c.kind === 'file') target = (c.area && c.area.isConnected) ? c.area : (c.el.closest('div, fieldset, li') || c.el.parentElement);
    if (c.kind === 'radio' || c.kind === 'buttons') target = c.els[0].parentElement && c.els.every((e) => c.els[0].parentElement.contains(e)) ? c.els[0].parentElement : c.el;
    if (c.kind === 'radio') target = c.el.closest('fieldset, [role=radiogroup]') || target;
    if (c.kind === 'combo') target = comboContainer(c.el);
    if (!target || !target.style) return;
    outlined.push([target, target.style.outline, target.style.outlineOffset]);
    target.style.outline = `2px solid ${color}`;
    target.style.outlineOffset = '2px';
  }

  function clearUi() {
    while (outlined.length) { const [t, o, off] = outlined.pop(); t.style.outline = o; t.style.outlineOffset = off; }
    const host = document.getElementById(PANEL_ID);
    if (host) host.remove();
  }

  function renderPanel(items) {
    for (const it of items) outline(it.ctrl, it.status === 'filled' ? COLORS.ok : it.status === 'warn' ? COLORS.warn : COLORS.skip);
    if (window !== window.top && !items.length) return;
    const host = document.createElement('div');
    host.id = PANEL_ID;
    host.style.cssText = 'position:fixed;z-index:2147483647;right:16px;bottom:16px;';
    const sh = host.attachShadow({ mode: 'open' });
    const groups = [
      ['warn', 'Needs your attention', COLORS.warn],
      ['filled', 'Filled & verified', COLORS.ok],
      ['skip', 'Left unchanged', COLORS.skip],
      ['policy', 'Left for you on purpose', COLORS.skip],
    ];
    const esc = (s) => String(s).replace(/[&<>"]/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch]));
    sh.innerHTML = `
      <style>
        :host { all: initial; }
        .p { font: 13px/1.4 system-ui, sans-serif; color: #111827; background: #fff; width: 340px; max-height: 70vh;
             display: flex; flex-direction: column; border-radius: 10px; box-shadow: 0 8px 30px rgba(0,0,0,.25); overflow: hidden; }
        @media (prefers-color-scheme: dark) { .p { background: #1f2937; color: #f3f4f6; } .it:hover { background: #374151 !important; } }
        header { display: flex; align-items: center; gap: 8px; padding: 10px 12px; border-bottom: 1px solid rgba(127,127,127,.25); }
        header b { flex: 1; }
        header { flex-wrap: wrap; }
        button { font: inherit; border: 1px solid rgba(127,127,127,.4); background: transparent; color: inherit; border-radius: 6px; padding: 3px 8px; cursor: pointer; }
        .body { overflow: auto; padding: 4px 0 8px; }
        h4 { margin: 10px 12px 4px; font-size: 12px; text-transform: uppercase; letter-spacing: .04em; display: flex; gap: 6px; align-items: center; }
        .dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; }
        .it { padding: 5px 12px; cursor: pointer; }
        .it:hover { background: #f3f4f6; }
        .t { font-weight: 600; }
        .m { opacity: .8; word-break: break-word; }
        .note { padding: 8px 12px; font-size: 12px; opacity: .75; border-top: 1px solid rgba(127,127,127,.25); }
      </style>
      <div class="p" role="dialog" aria-label="Job autofill results">
        <header><b>Autofill: ${items.filter((i) => i.status === 'filled').length} filled, ${items.filter((i) => i.status === 'warn').length} to check</b>
          <button id="remember" title="Save the answers you gave to questions your profile doesn't cover, and reuse them on later applications">Remember my answers</button>
          <button id="undo" title="Clear what was typed in">Undo</button><button id="x" aria-label="Close">✕</button></header>
        <div class="body">
          ${groups.map(([st, name, color]) => {
            const list = items.map((it, idx) => [it, idx]).filter(([it]) => it.status === st);
            if (!list.length) return '';
            return `<h4><span class="dot" style="background:${color}"></span>${name} (${list.length})</h4>` +
              list.map(([it, idx]) => `<div class="it" data-i="${idx}"><div class="t">${esc(it.title)}${it.required ? ' *' : ''}</div><div class="m">${esc(it.message || '')}</div></div>`).join('');
          }).join('')}
        </div>
        <div class="note">Nothing was submitted. Review the page before you click Submit.</div>
      </div>`;
    sh.getElementById('x').onclick = clearUi;
    sh.getElementById('undo').onclick = undo;
    sh.getElementById('remember').onclick = async () => {
      const r = await remember();
      sh.querySelector('header b').textContent = r.saved
        ? `Saved ${r.saved} answer${r.saved === 1 ? '' : 's'} for next time${r.skipped.length ? ` (${r.skipped.length} company-specific written answer${r.skipped.length === 1 ? '' : 's'} not saved)` : ''}.`
        : 'Answer the questions on this page first, then click again.';
    };
    sh.querySelectorAll('.it').forEach((d) => {
      d.onclick = () => {
        const el = items[+d.dataset.i].ctrl.el;
        el.scrollIntoView({ block: 'center', behavior: 'smooth' });
        try { el.focus({ preventScroll: true }); } catch (_) {}
      };
    });
    document.documentElement.appendChild(host);
  }

  window.__jobFill = { run, undo, remember, clearUi, _classify: classify, _gather: gatherControls, _companySlug: companySlug, _questionKey: questionKey };
})();
