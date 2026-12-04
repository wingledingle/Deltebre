(function () {
  'use strict';
  const F = window.JobFillFields;
  const I = window.JobFillImporter;
  const $ = (id) => document.getElementById(id);
  const HINTS = {
    phone: 'Include country code if you apply abroad, e.g. +1 512 555 0100',
    country: 'e.g. United States',
    state: 'e.g. TX or Texas',
    location: 'Used for "Location" boxes, e.g. Austin, TX',
    fullName: 'Leave blank to use first + last name',
    authCountries: 'Eligibility questions that name a country are only answered if it is listed here. Comma-separated.',
    salary: 'Only filled into boxes clearly asking for expected salary',
    authOnlyApplyHere: 'If Yes, questions like "authorized to work in the country of this job?" are answered too. If you sometimes apply abroad, leave it unanswered: those questions get flagged for you instead.',
  };
  const EXTRA = [
    { key: 'authCountries', title: 'Countries the eligibility answers apply to', group: 'Eligibility', kind: 'text' },
    { key: 'authOnlyApplyHere', title: 'I only apply to jobs located in these countries', group: 'Eligibility', kind: 'yesno' },
  ];
  let resumeFile = null;

  function build() {
    const groups = {};
    for (const f of [...F.FIELDS, ...EXTRA]) {
      if (f.kind === 'file' || f.group === 'Education') continue;
      (groups[f.group] = groups[f.group] || []).push(f);
    }
    $('fields').innerHTML = Object.entries(groups).map(([g, list]) => `
      <h2>${g}</h2><div class="grid">${list.map((f) => `
        <div class="f" data-key="${f.key}">
          <label for="f_${f.key}">${f.title}</label>
          ${f.kind === 'yesno'
            ? `<select id="f_${f.key}"><option value="">— don't answer —</option><option value="yes">Yes</option><option value="no">No</option></select>`
            : `<input id="f_${f.key}" autocomplete="off" spellcheck="false">`}
          ${HINTS[f.key] ? `<div class="hint">${HINTS[f.key]}</div>` : ''}
          <div class="err"></div>
        </div>`).join('')}</div>`).join('');
    document.querySelectorAll('.f input, .f select').forEach((el) => el.addEventListener('input', () => el.closest('.f').classList.remove('imported')));
  }

  // ----- Education & work-history lists -----
  const ENTRY_UI = {
    edu: { box: 'edu', name: 'Education', fields: [['school', 'School'], ['degree', 'Degree'], ['major', 'Field of study'], ['startYear', 'Start year'], ['endYear', 'End year']] },
    job: { box: 'jobs', name: 'Job', fields: [['company', 'Company'], ['title', 'Job title'], ['location', 'Location'], ['startYear', 'Start year'], ['endYear', 'End year']] },
  };
  const escA = (t) => String(t == null ? '' : t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  function renderEntries(type, list) {
    const ui = ENTRY_UI[type];
    $(ui.box).innerHTML = list.map((e, i) => `<div class="entry" data-type="${type}" data-i="${i}">
      <div class="top"><span>${ui.name} ${i + 1}</span><button class="rm">Remove</button></div>
      <div class="grid">${ui.fields.map(([k, t]) => `<div><label>${t}</label>${k === 'degree'
        ? `<select data-k="degree"><option value=""></option>${Object.keys(F.DEGREES).map((d) => `<option${norm(d) === norm(e.degree) || F.aliasesFor('degree', e.degree || '').includes(norm(d)) ? ' selected' : ''}>${escA(d)}</option>`).join('')}</select>`
        : `<input data-k="${k}" value="${escA(e[k])}"${/Year/.test(k) ? ' inputmode="numeric" maxlength="4" placeholder="YYYY"' : ''}>`}</div>`).join('')}</div></div>`).join('');
    $(ui.box).querySelectorAll('.rm').forEach((b) => { b.onclick = () => { const cur = readEntries(type); cur.splice(+b.closest('.entry').dataset.i, 1); renderEntries(type, cur); }; });
  }
  const norm = F.norm;
  function readEntries(type) {
    return [...$(ENTRY_UI[type].box).querySelectorAll('.entry')].map((d) => {
      const e = {};
      d.querySelectorAll('[data-k]').forEach((el) => { e[el.dataset.k] = el.value.trim(); });
      return e;
    });
  }

  function read() {
    const p = {};
    document.querySelectorAll('.f[data-key]').forEach((d) => { p[d.dataset.key] = $('f_' + d.dataset.key).value.trim(); });
    p.education = readEntries('edu').filter((e) => Object.values(e).some(Boolean));
    p.jobs = readEntries('job').filter((e) => Object.values(e).some(Boolean));
    return p;
  }
  function write(p) {
    p = p || {};
    for (const [k, v] of Object.entries(p)) { const el = $('f_' + k); if (el && typeof v === 'string') el.value = v; }
    let edu = Array.isArray(p.education) ? p.education : [];
    if (!edu.length && (p.school || p.degree || p.major)) edu = [{ school: p.school || '', degree: p.degree || '', major: p.major || '' }];
    renderEntries('edu', edu.length ? edu : [{}]);
    renderEntries('job', Array.isArray(p.jobs) && p.jobs.length ? p.jobs : [{}]);
  }

  function validate(p) {
    const errs = {};
    if (p.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(p.email)) errs.email = 'Not a valid email address.';
    if (p.phone && F.digits(p.phone).length < 7) errs.phone = 'Phone number looks too short.';
    for (const k of ['linkedin', 'github', 'website']) {
      if (p[k] && !/^https?:\/\/[^\s.]+\.[^\s]+$/i.test(p[k]) && !/^[^\s.]+\.[^\s]+$/.test(p[k])) errs[k] = 'Not a valid URL.';
    }
    if (p.linkedin && !/linkedin\.com/i.test(p.linkedin)) errs.linkedin = 'Should be a linkedin.com URL.';
    if (p.github && !/github\.com/i.test(p.github)) errs.github = 'Should be a github.com URL.';
    for (const e of [...(p.education || []), ...(p.jobs || [])]) {
      for (const y of [e.startYear, e.endYear]) if (y && !/^(19|20)\d\d$/.test(y)) errs._years = 'Years must be 4 digits, like 2019.';
    }
    if ((p.workAuthorized || p.needsSponsorship) && !p.authCountries) errs.authCountries = 'Needed so eligibility answers are only used for the right country.';
    return errs;
  }

  async function save() {
    const p = read();
    for (const k of ['linkedin', 'github', 'website']) if (p[k] && !/^https?:\/\//i.test(p[k])) p[k] = 'https://' + p[k];
    const errs = validate(p);
    document.querySelectorAll('.f .err').forEach((e) => { e.textContent = ''; });
    for (const [k, msg] of Object.entries(errs)) { const d = document.querySelector(`.f[data-key="${k}"] .err`); if (d) d.textContent = msg; }
    if (errs._years) $('saved').textContent = errs._years;
    if (Object.keys(errs).length) { if (!errs._years) $('saved').textContent = 'Fix the highlighted fields first.'; $('saved').className = 'warn-text'; return; }
    const pending = document.querySelectorAll('.f.imported').length;
    await chrome.storage.local.set({ profile: p, resumeFile });
    document.querySelectorAll('.f.imported').forEach((d) => d.classList.remove('imported'));
    write(p);
    $('saved').className = 'muted';
    $('saved').textContent = pending ? `Saved (including ${pending} imported value(s) you reviewed).` : 'Saved.';
  }

  function applySuggestions(s, source) {
    let n = 0;
    for (const [type, key] of [['edu', 'education'], ['job', 'jobs']]) {
      if (!Array.isArray(s[key]) || !s[key].length) continue;
      if (readEntries(type).some((e) => Object.values(e).some(Boolean))) continue; // never overwrite
      renderEntries(type, s[key]);
      $(ENTRY_UI[type].box).querySelectorAll('.entry').forEach((d) => d.classList.add('imported', 'f'));
      n += s[key].length;
    }
    for (const [k, v] of Object.entries(s)) {
      if (Array.isArray(v)) continue;
      const el = $('f_' + k);
      if (!el || !v || el.value.trim()) continue; // never overwrite what the user typed
      el.value = v;
      el.closest('.f').classList.add('imported');
      n++;
    }
    $('importMsg').className = n ? '' : 'muted';
    $('importMsg').textContent = n ? `Read ${source}: ${n} value(s) filled in below. Check the orange fields, add anything missing, then Save.` : `Nothing new found in ${source} (values you already entered are never overwritten).`;
  }

  async function renderAnswers() {
    const { answers = [] } = await chrome.storage.local.get('answers');
    const box = $('answers');
    if (!answers.length) { box.innerHTML = '<p class="muted">None yet.</p>'; return; }
    const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    box.innerHTML = answers.map((e, i) => `<div class="ans" data-i="${i}">
        <div>${esc(e.label || e.q)}</div>
        ${e.kind === 'textarea' ? `<textarea rows="2">${esc(e.a)}</textarea>` : `<input value="${esc(e.a)}">`}
        <button class="del">Delete</button></div>`).join('');
    box.querySelectorAll('.ans').forEach((row) => {
      const i = +row.dataset.i;
      row.querySelector('input, textarea').onchange = async (ev) => {
        const { answers: cur = [] } = await chrome.storage.local.get('answers');
        if (cur[i]) { cur[i].a = ev.target.value.trim(); await chrome.storage.local.set({ answers: cur.filter((x) => x.a) }); }
        renderAnswers();
      };
      row.querySelector('.del').onclick = async () => {
        const { answers: cur = [] } = await chrome.storage.local.get('answers');
        cur.splice(i, 1);
        await chrome.storage.local.set({ answers: cur });
        renderAnswers();
      };
    });
  }
  chrome.storage.onChanged.addListener((ch) => { if (ch.answers) renderAnswers(); });

  async function init() {
    renderAnswers();
    build();
    const { profile = {}, resumeFile: rf = null } = await chrome.storage.local.get(['profile', 'resumeFile']);
    write(profile);
    resumeFile = rf;
    $('resumeName').textContent = rf ? `Saved: ${rf.name} (${Math.round(rf.size / 1024)} KB) — choose a file to replace it.` : 'No resume saved yet.';
  }

  $('save').onclick = save;
  $('addEdu').onclick = () => renderEntries('edu', [...readEntries('edu'), {}]);
  $('addJob').onclick = () => renderEntries('job', [...readEntries('job'), {}]);
  $('importText').onclick = () => applySuggestions(I.fromText($('paste').value), 'the pasted text');
  $('importJsonBtn').onclick = () => $('importJson').click();
  $('importJson').onchange = async (e) => {
    try { applySuggestions(I.fromJsonResume(JSON.parse(await e.target.files[0].text())), 'the JSON Resume'); }
    catch (err) { $('importMsg').textContent = 'That file is not valid JSON Resume.'; }
  };
  $('resumeInput').onchange = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    if (file.size > 8 * 1024 * 1024) { $('resumeName').textContent = 'File is over 8 MB — most application sites reject that.'; return; }
    const buf = new Uint8Array(await file.arrayBuffer());
    let bin = '';
    for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
    resumeFile = { name: file.name, type: file.type, size: file.size, data: btoa(bin) };
    $('resumeName').textContent = `${file.name} — will be attached to applications once you Save.`;
    $('importMsg').className = 'muted';
    $('importMsg').textContent = 'Reading your resume…';
    try {
      const r = await window.JobFillExtract.extractResume(file);
      $('paste').value = r.text + (r.links.length ? '\n\nLinks:\n' + r.links.join('\n') : '');
      applySuggestions(I.fromText(r.text, r.links), file.name);
    } catch (err) {
      $('importMsg').className = 'warn-text';
      $('importMsg').textContent = err.message || String(err);
      $('textBox').open = true;
    }
  };
  $('export').onclick = async () => {
    const { answers = [] } = await chrome.storage.local.get('answers');
    const blob = new Blob([JSON.stringify({ profile: read(), answers }, null, 2)], { type: 'application/json' });
    const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: 'job-autofill-profile.json' });
    a.click();
  };
  $('importProfileBtn').onclick = () => $('importProfile').click();
  $('importProfile').onchange = async (e) => {
    try {
      const b = JSON.parse(await e.target.files[0].text());
      write(b.profile);
      if (Array.isArray(b.answers)) await chrome.storage.local.set({ answers: b.answers });
      $('saved').textContent = 'Restored — click Save to keep your profile.';
    }
    catch (err) { $('saved').textContent = 'Not a valid backup file.'; }
  };
  init();
})();
