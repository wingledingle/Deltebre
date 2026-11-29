/*
 * In-page form filler. Injected on demand (never runs until you click "Fill").
 *
 * Correctness rules, in priority order:
 *  1. Never submit anything. Never click buttons.
 *  2. Never overwrite a field that already has a value.
 *  3. Only fill when exactly one profile field matches with high confidence.
 *     Any conflict between signals (label vs. name vs. autocomplete) => ask the user.
 *  4. Never answer sensitive questions (EEO, disability, veteran, DOB, SSN, ...).
 *  5. Never fill fields that are about another person (references, emergency contact).
 *  6. After filling, re-read every field and flag anything the page changed or rejected.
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

  // Prefix tokens that are allowed in front of a matching name/id ("job_application[first_name]").
  const GENERIC_ATTR_TOKENS = new Set(['job', 'application', 'applicant', 'candidate', 'input', 'field', 'form',
    'contact', 'personal', 'info', 'information', 'details', 'detail', 'legal', 'section', 'name', 'address',
    'phone', 'user', 'profile', 'basic', 'your', 'my', 'me', 'person', 'data', 'value', 'txt', 'text', 'fld',
    'cards', 'card', 'urls', 'social', 'links', 'link', 'primary', 'home', 'current', 'main']);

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
    if (!el.isConnected) return false;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden') return false;
    return el.getClientRects().length > 0;
  }

  function textOf(node) {
    if (!node) return '';
    const clone = node.cloneNode(true);
    if (clone.querySelectorAll) {
      clone.querySelectorAll('input, select, textarea, option, script, style, noscript, button, [aria-hidden="true"]')
        .forEach((n) => n.remove());
    }
    return (clone.textContent || '').replace(/\s+/g, ' ').trim();
  }

  function byIds(ids, doc) {
    return String(ids || '').split(/\s+/).filter(Boolean)
      .map((id) => textOf(doc.getElementById(id))).filter(Boolean).join(' ');
  }

  const hasControl = (n) => n.nodeType === 1 &&
    (n.matches('input:not([type=hidden]), select, textarea') || n.querySelector('input:not([type=hidden]), select, textarea'));

  /** Text placed just before an element (e.g. <div class="label">Phone</div><div><input></div>). */
  function nearbyText(el, stopAt) {
    let node = el;
    for (let depth = 0; depth < 5 && node && node !== stopAt; depth++) {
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
      // Going up would mix in other fields' labels.
      if (node.querySelectorAll('input:not([type=hidden]):not([type=radio]):not([type=checkbox]), select, textarea').length > 1) break;
    }
    return '';
  }

  function ownLabel(el) {
    const doc = el.ownerDocument;
    const lb = el.getAttribute('aria-labelledby');
    if (lb) { const t = byIds(lb, el.getRootNode().getElementById ? el.getRootNode() : doc); if (t) return { text: t, src: 'aria-labelledby' }; }
    if (el.labels && el.labels.length) {
      for (const l of el.labels) { const t = textOf(l); if (t) return { text: t, src: 'label' }; }
    }
    const al = el.getAttribute('aria-label');
    if (al && al.trim()) return { text: al.trim(), src: 'aria-label' };
    const t = nearbyText(el);
    if (t) return { text: t, src: 'nearby' };
    return { text: '', src: '' };
  }

  function radioQuestion(radios) {
    const first = radios[0];
    const doc = first.ownerDocument;
    const group = first.closest('[role=radiogroup]');
    if (group) {
      const t = byIds(group.getAttribute('aria-labelledby'), doc) || (group.getAttribute('aria-label') || '').trim();
      if (t) return t;
    }
    const fs = first.closest('fieldset');
    if (fs && radios.every((r) => fs.contains(r))) {
      const lg = fs.querySelector('legend');
      if (lg && textOf(lg)) return textOf(lg);
    }
    // Smallest container holding all radios, then the text right before it.
    let c = first.parentElement;
    while (c && !radios.every((r) => c.contains(r))) c = c.parentElement;
    while (c && c.parentElement && radios.length === c.querySelectorAll('input[type=radio]').length &&
      !c.matches('form, body') && !textBefore(c)) c = c.parentElement;
    return c ? textBefore(c) : '';

    function textBefore(node) {
      let sib = node.previousSibling;
      while (sib) {
        if (sib.nodeType === 3 && sib.textContent.trim()) return sib.textContent.replace(/\s+/g, ' ').trim();
        if (sib.nodeType === 1) { if (hasControl(sib)) return ''; const t = textOf(sib); if (t) return t; }
        sib = sib.previousSibling;
      }
      return '';
    }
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

  /** Candidate normalized strings from an attribute, only allowing "generic" prefixes. */
  function attrCandidates(raw) {
    const toks = norm(raw).split(' ').filter((t) => t && !/^\d+$/.test(t));
    const out = [];
    for (let i = 0; i < toks.length; i++) {
      const prefix = toks.slice(0, i);
      if (prefix.every((t) => GENERIC_ATTR_TOKENS.has(t))) out.push(toks.slice(i).join(' '));
    }
    return out;
  }

  function isRequired(el, labelRaw) {
    return !!(el.required || el.getAttribute('aria-required') === 'true' || /[*✱∗⁎＊✲✳†]/.test(labelRaw || ''));
  }

  // ---------- classification ----------

  function matchesAny(res, s) { return !!s && res.some((r) => r.test(s)); }

  /**
   * Decide which profile key (if any) a control should get.
   * Returns { key } or { status, reason }.
   */
  function classify(ctrl) {
    const { el, kind, label, placeholder } = ctrl;
    const labelFull = norm(label);
    const labelCore = normCore(label);
    const attrs = attrStrings(el);
    const attrNorm = attrs.map(norm).join(' ');
    const everything = [labelFull, norm(placeholder), attrNorm].join(' | ');

    if (F.NEVER_FILL.some((r) => r.test(labelFull) || r.test(attrNorm))) {
      return { status: 'policy', reason: 'Sensitive question — left for you to answer.' };
    }

    // Yes/no questions (selects and radio groups only).
    if (kind === 'radio' || kind === 'select') {
      const yn = F.FIELDS.filter((f) => f.kind === 'yesno' &&
        matchesAny(f.question, labelFull) && !matchesAny(f.not || [], labelFull));
      if (yn.length > 1) return { status: 'warn', reason: 'Matches several eligibility questions — please answer yourself.' };
      if (yn.length === 1) return { key: yn[0].key, via: 'question' };
      if (kind === 'radio') return { status: 'unknown' };
    }

    if (kind === 'file') {
      const t = [labelFull, attrNorm, norm(el.getAttribute('accept'))].join(' ');
      if (/\bcover\b|\btranscript|\bportfolio|\bwriting sample|\bphoto|\bheadshot|\bcertificat/.test(t)) return { status: 'unknown' };
      if (/\b(resume|cv|curriculum vitae)\b/.test(t)) return { key: 'resume', via: 'label' };
      return { status: 'unknown' };
    }

    const found = new Map(); // key -> best score
    const add = (key, score) => { if (!found.has(key) || found.get(key) < score) found.set(key, score); };

    // 1. autocomplete
    const acTokens = String(el.getAttribute('autocomplete') || '').toLowerCase().split(/\s+/).filter(Boolean);
    const ac = acTokens[acTokens.length - 1];
    if (ac && ac !== 'on' && ac !== 'off') {
      for (const f of F.FIELDS) if (f.ac && f.ac.includes(ac)) add(f.key, 100);
    }
    // 2. label (anchored)
    let labelMatched = false;
    for (const f of F.FIELDS) {
      if (f.kind !== 'text') continue;
      if (matchesAny(f.label || [], labelCore)) { add(f.key, 80); labelMatched = true; }
    }
    // 3. placeholder, only when there is no label
    if (!labelCore && placeholder) {
      for (const f of F.FIELDS) if (f.kind === 'text' && matchesAny(f.label || [], normCore(placeholder))) add(f.key, 70);
    }
    // 4. name / id attributes — only when there is no visible label. A visible label is what the
    //    applicant reads, so it is the authority; developer ids are often stale (Workday names its
    //    "State" dropdown "countryRegion").
    if (!labelCore) {
      for (const raw of attrs) {
        for (const cand of attrCandidates(raw)) {
          for (const f of F.FIELDS) if (f.kind === 'text' && matchesAny(f.attr || [], cand)) add(f.key, 60);
        }
      }
    }
    // (An input's type alone — e.g. an unlabeled type="email" box — is never enough: it could be
    //  a manager's or a reference's address.)
    const type = (el.getAttribute('type') || '').toLowerCase();

    if (found.size === 0) return { status: 'unknown' };
    if (found.size > 1) {
      const names = [...found.keys()].map((k) => F.byKey[k].title).join(' / ');
      return { status: 'warn', reason: `Unclear which field this is (${names}) — please fill it yourself.` };
    }
    const key = [...found.keys()][0];

    // Fields about other people.
    if (F.PERSONAL_KEYS.has(key)) {
      const ctx = norm(sectionContext(el));
      if (F.OTHER_PERSON_CONTEXT.test(ctx) || F.OTHER_PERSON_CONTEXT.test(everything)) {
        return { status: 'skip', reason: 'Looks like this is about someone else (a reference, emergency contact, or past employer).' };
      }
    }
    // Type sanity.
    if (type === 'email' && key !== 'email') return { status: 'warn', reason: 'Email-type box with a non-email label — please check.' };
    if (key === 'email' && kind === 'text' && type && !['email', 'text', ''].includes(type)) return { status: 'unknown' };
    return { key, via: 'match', score: found.get(key) };
  }

  // ---------- values ----------

  function profileValue(profile, key) {
    const v = profile[key];
    if (key === 'fullName' && !v && profile.firstName && profile.lastName) return `${profile.firstName} ${profile.lastName}`.trim();
    return v == null ? '' : String(v).trim();
  }

  function isPlaceholderOption(opt) {
    if (!opt) return true;
    const t = norm(opt.text);
    return opt.value === '' || !t || /^(select|choose|please|pick|none selected|\-+)/.test(t) || t === 'select one';
  }

  function yesNoOf(text) {
    const t = norm(text);
    if (/^(yes|y|true)\b/.test(t)) return 'yes';
    if (/^(no|n|false)\b/.test(t)) return 'no';
    return null;
  }

  function countryGuard(key, question, profile) {
    if (key !== 'workAuthorized' && key !== 'needsSponsorship') return null;
    const mentioned = F.countriesMentioned(norm(question));
    if (!mentioned.length) return null;
    const mine = String(profile.authCountries || '').split(/[,;\n]/).map(F.canonicalCountry).filter(Boolean);
    if (!mine.length) return 'Question is about a specific country; set "Countries this applies to" in your profile.';
    if (mentioned.some((c) => !mine.includes(c))) return `Question mentions ${mentioned.join(', ')}, which isn't in your profile's country list.`;
    return null;
  }

  function pickSelectOption(sel, key, value) {
    const opts = [...sel.options].filter((o) => !o.disabled && !isPlaceholderOption(o));
    let hits;
    if (F.byKey[key].kind === 'yesno') {
      hits = opts.filter((o) => yesNoOf(o.text) === value);
    } else {
      const aliases = new Set(F.aliasesFor(key, value));
      hits = opts.filter((o) => aliases.has(norm(o.text)) || aliases.has(norm(o.value)));
      if (!hits.length && (key === 'country' || key === 'state')) {
        // e.g. option "United States (+1)" is NOT accepted — only exact alias matches.
      }
    }
    if (hits.length === 1) return { opt: hits[0] };
    if (hits.length > 1) return { reason: `Several options match "${value}" — please choose.` };
    return { reason: `No option matching "${value}" — please choose.` };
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

  function setNativeValue(el, value) {
    const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype
      : el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
    try { el.focus({ preventScroll: true }); } catch (_) {}
    el.dispatchEvent(new KeyboardEvent('keydown', { bubbles: true }));
    setter.call(el, value);
    el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: value }));
    el.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
    try { el.blur(); } catch (_) {}
    el.dispatchEvent(new FocusEvent('focusout', { bubbles: true }));
  }

  function b64ToBytes(b64) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return bytes;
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
        const gk = (el.form ? 'f' : 'd') + ':' + (el.name || ('__' + (el.closest('fieldset,[role=radiogroup]') || el.parentElement).tagName + Math.random()));
        if (!radioGroups.has(gk)) radioGroups.set(gk, []);
        radioGroups.get(gk).push(el);
        continue;
      }
      if (tag === 'input' && type === 'file') { controls.push({ el, kind: 'file' }); continue; }
      if (el.readOnly) continue;
      if (!isVisible(el)) continue;
      if (tag === 'select') controls.push({ el, kind: 'select' });
      else if (tag === 'textarea') controls.push({ el, kind: 'textarea' });
      else if (tag === 'input' && TEXT_TYPES.has(type)) controls.push({ el, kind: 'text' });
    }
    for (const radios of radioGroups.values()) controls.push({ el: radios[0], els: radios, kind: 'radio' });
    controls.sort((a, b) => (a.el.compareDocumentPosition(b.el) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
    for (const c of controls) {
      if (c.kind === 'radio') { c.label = radioQuestion(c.els); c.placeholder = ''; }
      else {
        const l = ownLabel(c.el);
        c.label = l.text;
        c.labelSrc = l.src;
        c.placeholder = c.el.getAttribute('placeholder') || '';
      }
      c.required = c.kind === 'radio' ? c.els.some((r) => r.required) || /[*✱∗⁎＊✲✳†]/.test(c.label) : isRequired(c.el, c.label);
      c.display = (c.label || c.placeholder || c.el.getAttribute('name') || '(unlabeled field)')
        .replace(/[*✱∗⁎＊✲✳†]/g, '').replace(/\s+/g, ' ').trim().slice(0, 90);
    }
    return controls;
  }

  function isEmpty(c) {
    if (c.kind === 'radio') return !c.els.some((r) => r.checked);
    if (c.kind === 'select') return c.el.selectedIndex < 0 || isPlaceholderOption(c.el.options[c.el.selectedIndex]);
    if (c.kind === 'file') return !(c.el.files && c.el.files.length);
    return !c.el.value.trim();
  }

  async function run(profile, resumeFile, opts = {}) {
    clearUi();
    const doc = document;
    const controls = gatherControls(doc);
    const items = [];
    const usedKeys = new Map();
    const push = (c, status, message, extra = {}) => items.push({ ctrl: c, status, message, title: c.display, required: c.required, ...extra });

    for (const c of controls) {
      const cls = classify(c);
      if (!cls.key) {
        if (cls.status === 'unknown') {
          if (c.required && isEmpty(c)) push(c, 'warn', 'Required — not in your profile, please fill in.');
          continue;
        }
        push(c, cls.status, cls.reason);
        continue;
      }
      const key = cls.key;
      const def = F.byKey[key];
      c.key = key;

      // One field per key, except keys like email ("confirm email").
      if (!def.multi && usedKeys.has(key)) {
        push(c, 'warn', `Also looks like "${def.title}", which was already filled above — please check this one yourself.`);
        continue;
      }

      // Resume upload
      if (key === 'resume') {
        if (!resumeFile || !resumeFile.data) { push(c, 'warn', 'Resume upload — no resume file saved in your profile.'); continue; }
        if (!isEmpty(c)) { push(c, 'skip', 'A file is already attached — left unchanged.'); usedKeys.set(key, c); continue; }
        try {
          const file = new File([b64ToBytes(resumeFile.data)], resumeFile.name, { type: resumeFile.type || 'application/pdf' });
          const dt = new DataTransfer();
          dt.items.add(file);
          c.el.files = dt.files;
          c.el.dispatchEvent(new Event('input', { bubbles: true }));
          c.el.dispatchEvent(new Event('change', { bubbles: true }));
          usedKeys.set(key, c);
          push(c, 'filled', `Attached ${resumeFile.name}`, { key, intended: resumeFile.name });
        } catch (e) {
          push(c, 'warn', 'Could not attach the resume here — please upload it manually.');
        }
        continue;
      }

      let value;
      if (def.kind === 'yesno') {
        value = String(profile[key] || '').toLowerCase();
        if (value !== 'yes' && value !== 'no') { push(c, 'warn', `"${def.title}" isn't answered in your profile.`); continue; }
        const guard = countryGuard(key, c.label, profile);
        if (guard) { push(c, 'warn', guard); continue; }
      } else {
        value = profileValue(profile, key);
        if (!value) {
          if (c.required && isEmpty(c)) push(c, 'warn', `Required — "${def.title}" is empty in your profile.`);
          continue;
        }
      }

      if (!isEmpty(c)) {
        const cur = c.kind === 'select' ? c.el.options[c.el.selectedIndex].text
          : c.kind === 'radio' ? radioOptionText(c.els.find((r) => r.checked)) : c.el.value;
        const same = def.kind === 'yesno' ? yesNoOf(cur) === value : valuesEqual(key, cur, value);
        usedKeys.set(key, c);
        if (same) push(c, 'filled', `Already correct: ${cur}`, { key, already: true });
        else push(c, 'skip', `Already had "${cur}" — left unchanged (your profile says "${value}").`);
        continue;
      }

      if (c.kind === 'text' || c.kind === 'textarea') {
        const el = c.el;
        const role = (el.getAttribute('role') || '').toLowerCase();
        if (role === 'combobox' || el.getAttribute('aria-autocomplete') === 'list' || el.getAttribute('aria-haspopup') === 'listbox') {
          push(c, 'warn', `Search-as-you-type field — type "${value}" and pick from the list.`); continue;
        }
        if (def.kind === 'yesno') { push(c, 'warn', `Free-text answer to "${def.title}" — please answer yourself.`); continue; }
        if (el.maxLength > 0 && value.length > el.maxLength) { push(c, 'warn', `Your value is longer than this box allows (${el.maxLength} chars).`); continue; }
        const type = (el.getAttribute('type') || '').toLowerCase();
        if (type === 'number' && !/^-?\d+(\.\d+)?$/.test(value)) { push(c, 'warn', 'Numbers-only box — please fill in.'); continue; }
        if (type === 'url' && !/^https?:\/\//i.test(value)) value = 'https://' + value;
        c.prev = el.value;
        setNativeValue(el, value);
        usedKeys.set(key, c);
        push(c, 'filled', value, { key, intended: value });
      } else if (c.kind === 'select') {
        const pick = pickSelectOption(c.el, key, value);
        if (!pick.opt) { push(c, 'warn', pick.reason); continue; }
        c.prev = c.el.value;
        setNativeValue(c.el, pick.opt.value);
        usedKeys.set(key, c);
        push(c, 'filled', pick.opt.text.trim(), { key, intended: pick.opt.value, option: pick.opt });
      } else if (c.kind === 'radio') {
        const hits = c.els.filter((r) => yesNoOf(radioOptionText(r)) === value);
        if (hits.length !== 1) { push(c, 'warn', hits.length ? 'Several options match — please choose.' : 'Couldn\'t find a clear Yes/No option — please choose.'); continue; }
        hits[0].click();
        if (!hits[0].checked) { hits[0].checked = true; hits[0].dispatchEvent(new Event('change', { bubbles: true })); }
        usedKeys.set(key, c);
        push(c, 'filled', radioOptionText(hits[0]), { key, intended: hits[0] });
      }
    }

    // ---- verification pass: let frameworks re-render, then re-read every value ----
    await new Promise((r) => setTimeout(r, opts.verifyDelay ?? 400));
    for (const it of items) {
      if (it.status !== 'filled' || it.already) continue;
      const c = it.ctrl;
      let ok = false, actual = '';
      if (c.kind === 'radio') { ok = it.intended.checked && it.intended.isConnected; actual = ok ? 'selected' : 'not selected'; }
      else if (c.kind === 'select') { actual = c.el.selectedIndex >= 0 ? c.el.options[c.el.selectedIndex].text : ''; ok = c.el.value === it.intended; }
      else if (c.kind === 'file') { ok = !!(c.el.files && c.el.files.length && c.el.files[0].name === it.intended); actual = ok ? 'attached' : 'missing'; }
      else { actual = c.el.value; ok = c.el.isConnected && valuesEqual(it.key, actual, it.intended); }
      if (!ok) {
        it.status = 'warn';
        it.message = `The page didn't accept the value (now shows "${actual}") — please check.`;
      }
    }

    // ---- anything required and still empty that we didn't already report ----
    const reported = new Set(items.map((i) => i.ctrl));
    for (const c of controls) {
      if (!reported.has(c) && c.required && isEmpty(c)) items.push({ ctrl: c, status: 'warn', title: c.display, message: 'Required and still empty.', required: true });
    }

    lastRun = items;
    if (opts.ui !== false) renderPanel(items);
    return summarize(items);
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
      else if (c.kind === 'file') { c.el.files = new DataTransfer().files; c.el.dispatchEvent(new Event('change', { bubbles: true })); }
      else setNativeValue(c.el, c.prev || '');
      n++;
    }
    clearUi();
    lastRun = null;
    return n;
  }

  // ---------- UI ----------

  const outlined = [];
  function outline(el, color) {
    let target = el;
    if (el.type === 'file' && !isVisible(el)) target = el.closest('div, fieldset, li') || el.parentElement;
    if (el.type === 'radio') target = el.closest('fieldset, [role=radiogroup]') || (el.labels && el.labels[0]) || el;
    if (!target) return;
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
    for (const it of items) {
      outline(it.ctrl.el, it.status === 'filled' ? COLORS.ok : it.status === 'warn' ? COLORS.warn : COLORS.skip);
    }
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
          <button id="undo" title="Clear what was filled">Undo</button><button id="x" aria-label="Close">✕</button></header>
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
    sh.querySelectorAll('.it').forEach((d) => {
      d.onclick = () => {
        const el = items[+d.dataset.i].ctrl.el;
        el.scrollIntoView({ block: 'center', behavior: 'smooth' });
        try { el.focus({ preventScroll: true }); } catch (_) {}
      };
    });
    document.documentElement.appendChild(host);
  }

  window.__jobFill = { run, undo, clearUi, _classify: classify, _gather: gatherControls };
})();
