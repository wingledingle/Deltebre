// Loads the real unpacked extension into Chromium and drives it end to end.
const { test, before, after } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const http = require('node:http');
const { chromium } = require('playwright');

const SRC = path.join(__dirname, '..', 'extension');
let ctx, worker, extId, server, base, tmp;

before(async () => {
  // Copy the extension and grant host access up front: in real use, the click on the toolbar
  // button grants it (activeTab), which automation can't do.
  tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'jobfill-'));
  const ext = path.join(tmp, 'ext');
  fs.cpSync(SRC, ext, { recursive: true });
  const m = JSON.parse(fs.readFileSync(path.join(ext, 'manifest.json')));
  m.host_permissions = ['<all_urls>'];
  fs.writeFileSync(path.join(ext, 'manifest.json'), JSON.stringify(m));

  const root = path.join(__dirname, '..');
  server = http.createServer((req, res) => {
    const f = path.join(root, decodeURIComponent(req.url.split('?')[0]));
    if (!f.startsWith(root) || !fs.existsSync(f)) { res.writeHead(404); return res.end(); }
    res.writeHead(200, { 'content-type': f.endsWith('.html') ? 'text/html; charset=utf-8' : 'application/javascript; charset=utf-8' });
    fs.createReadStream(f).pipe(res);
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;

  ctx = await chromium.launchPersistentContext(path.join(tmp, 'profile'), {
    channel: 'chromium', // the full browser; the headless shell can't load extensions
    headless: true,
    args: [`--disable-extensions-except=${ext}`, `--load-extension=${ext}`],
  });
  worker = ctx.serviceWorkers()[0] || await ctx.waitForEvent('serviceworker');
  extId = new URL(worker.url()).host;
});

after(async () => {
  await ctx?.close();
  server?.close();
  fs.rmSync(tmp, { recursive: true, force: true });
});

test('options page: import resume text, save profile and resume file', async () => {
  const pages = ctx.pages();
  const page = pages.find((p) => p.url().includes('options.html')) || await ctx.newPage();
  await page.goto(`chrome-extension://${extId}/options.html`);
  await page.click('#textBox summary');
  await page.fill('#paste', 'Ada Lovelace\nAustin, TX 78701 | ada@example.com | (512) 555-0100\nlinkedin.com/in/ada');
  await page.click('#importText');
  assert.equal(await page.inputValue('#f_firstName'), 'Ada');
  assert.ok(await page.$('.f.imported[data-key=email]'), 'imported values are highlighted for review');
  await page.selectOption('#f_workAuthorized', 'yes');
  await page.click('#save');
  assert.match(await page.textContent('#saved'), /Fix/, 'refuses to save eligibility answers without a country');
  await page.fill('#f_authCountries', 'United States');
  await page.selectOption('#f_needsSponsorship', 'no');
  await page.setInputFiles('#resumeInput', { name: 'Ada_CV.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 test') });
  await page.waitForFunction(() => /will be attached/.test(document.getElementById('resumeName').textContent) && !/Reading/.test(document.getElementById('importMsg').textContent));
  assert.equal(await page.inputValue('#f_firstName'), 'Ada', 'a broken file never clobbers entered values');
  await page.click('#save');
  assert.match(await page.textContent('#saved'), /Saved/);
  const stored = await worker.evaluate(() => chrome.storage.local.get(['profile', 'resumeFile']));
  assert.equal(stored.profile.email, 'ada@example.com');
  assert.equal(stored.profile.linkedin, 'https://linkedin.com/in/ada');
  assert.equal(stored.resumeFile.name, 'Ada_CV.pdf');
  await page.close();
});

async function fillViaExtension(url) {
  const page = await ctx.newPage();
  await page.goto(url);
  await page.waitForLoadState('networkidle');
  // Same calls lib/inject.js makes, run from the extension's service worker.
  const summary = await worker.evaluate(async (u) => {
    const [tab] = await chrome.tabs.query({ url: u });
    const target = { tabId: tab.id, allFrames: true };
    await chrome.scripting.executeScript({ target, files: ['lib/fields.js', 'content/filler.js'] });
    const { profile, resumeFile, answers = [] } = await chrome.storage.local.get(['profile', 'resumeFile', 'answers']);
    const res = await chrome.scripting.executeScript({ target, func: (p, r) => window.__jobFill.run(p, r), args: [{ ...profile, _answers: answers }, resumeFile ?? null] });
    return res.map((r) => r.result);
  }, url);
  return { page, summary };
}

test('fills a Greenhouse-style page from the isolated content-script world', async () => {
  const { page, summary } = await fillViaExtension(`${base}/tests/fixtures/greenhouse.html`);
  assert.equal(await page.inputValue('#first_name'), 'Ada');
  assert.equal(await page.inputValue('#email'), 'ada@example.com');
  assert.equal(await page.$eval('#q3', (e) => e.options[e.selectedIndex].text), 'Yes');
  assert.equal(await page.$eval('#q4', (e) => e.options[e.selectedIndex].text), 'Please select', 'job-location-dependent question flagged');
  assert.equal(await page.$eval('#resume_fieldset .filename', (e) => e.textContent), 'Ada_CV.pdf', 'site shows the attached file');
  assert.equal(await page.evaluate(() => window.submitted), false);
  assert.ok(summary[0].filled >= 6);
  await page.close();
});

test('React state updates when filled from the isolated world', async () => {
  const { page } = await fillViaExtension(`${base}/tests/fixtures/react.html`);
  const s = await page.evaluate(() => window.reactState);
  assert.equal(s.firstName, 'Ada');
  assert.equal(s.email, 'ada@example.com');
  assert.equal(s.country, 'US'); // country inferred from "TX" during import, matched to the dropdown
  assert.equal(s.auth, 'y');
  await page.close();
});

test('fills a cross-origin form embedded in an iframe', async () => {
  const { page, summary } = await fillViaExtension(`${base}/tests/fixtures/embed.html`);
  const frame = page.frames().find((f) => f.url().includes('lever.html'));
  assert.ok(frame.url().startsWith('http://localhost:'), 'iframe is cross-origin');
  assert.equal(await frame.inputValue('input[name=email]'), 'ada@example.com');
  assert.equal(await frame.inputValue('input[name=name]'), 'Ada Lovelace');
  assert.ok(summary.some((f) => f && f.frame === 'iframe' && f.filled > 0));
  await page.close();
});

async function uploadResume(file) {
  const page = await ctx.newPage();
  await page.goto(`chrome-extension://${extId}/options.html`);
  await page.setInputFiles('#resumeInput', path.join(__dirname, 'fixtures', file));
  await page.waitForFunction(() => !/Reading/.test(document.getElementById('importMsg').textContent));
  const v = (k) => page.inputValue('#f_' + k);
  return { page, v, msg: await page.textContent('#importMsg') };
}

test('reads a PDF resume: caps name, column layout, hidden LinkedIn link', async () => {
  // Start from an empty profile so nothing is pre-filled.
  await worker.evaluate(() => chrome.storage.local.clear());
  const { page, v, msg } = await uploadResume('resume.pdf');
  assert.match(msg, /Read resume\.pdf/);
  assert.equal(await v('firstName'), 'Ada');
  assert.equal(await v('lastName'), 'Lovelace');
  assert.equal(await v('email'), 'ada@example.com');
  assert.equal(await v('phone'), '(512) 555-0100');
  assert.equal(await v('city'), 'Austin');
  assert.equal(await v('state'), 'Texas');
  assert.equal(await v('postalCode'), '78701');
  assert.equal(await v('country'), 'United States');
  assert.equal(await v('linkedin'), 'https://www.linkedin.com/in/ada-lovelace');
  assert.equal(await v('github'), 'https://github.com/adalove');
  assert.ok(await page.$('.f.imported[data-key=linkedin]'), 'imported values are flagged for review');
  await page.fill('#f_authCountries', 'United States');
  await page.click('#save');
  const stored = await worker.evaluate(() => chrome.storage.local.get(['profile', 'resumeFile']));
  assert.equal(stored.resumeFile.name, 'resume.pdf');
  assert.equal(Buffer.from(stored.resumeFile.data, 'base64').length, fs.statSync(path.join(__dirname, 'fixtures/resume.pdf')).size);
  assert.equal(stored.profile.firstName, 'Ada');
  await page.close();
});

test('reads a Word .docx resume, including a hyperlinked "LinkedIn"', async () => {
  await worker.evaluate(() => chrome.storage.local.clear());
  const { page, v, msg } = await uploadResume('resume.docx');
  assert.match(msg, /Read resume\.docx/);
  assert.equal(await v('firstName'), 'Grace');
  assert.equal(await v('lastName'), 'Hopper');
  assert.equal(await v('email'), 'grace@example.org');
  assert.equal(await v('phone'), '+1 (703) 555-0142');
  assert.equal(await v('city'), 'Arlington');
  assert.equal(await v('state'), 'VA');
  assert.equal(await v('linkedin'), 'https://www.linkedin.com/in/gracehopper');
  await page.close();
});

test('a scanned (image-only) PDF gives a clear message instead of bad data', async () => {
  await worker.evaluate(() => chrome.storage.local.clear());
  const { page, v, msg } = await uploadResume('scanned.pdf');
  assert.match(msg, /scanned image/);
  assert.equal(await v('firstName'), '');
  assert.equal(await page.$eval('#textBox', (d) => d.open), true, 'paste box opened as fallback');
  await page.close();
});

test('answer bank through the real extension: saved to storage, reused on the next form, editable on the profile page', async () => {
  await worker.evaluate(() => chrome.storage.local.set({ profile: { firstName: 'Ada', email: 'ada@example.com' }, answers: [] }));
  const { page } = await fillViaExtension(`${base}/tests/fixtures/custom.html?co=Acme`);
  await page.selectOption('#hear', { label: 'Referral' });
  await page.fill('#notice', '1 month');
  // Click the panel's "Remember my answers" button, as a user would.
  await page.locator('#__jobfill_panel_host').locator('#remember').click();
  await page.waitForTimeout(300);
  const { answers } = await worker.evaluate(() => chrome.storage.local.get('answers'));
  assert.deepEqual(answers.map((e) => e.a).sort(), ['1 month', 'Referral']);
  await page.close();

  const second = await fillViaExtension(`${base}/tests/fixtures/custom.html?co=Globex`);
  assert.equal(await second.page.$eval('#hear', (e) => e.options[e.selectedIndex].text), 'Referral');
  assert.equal(await second.page.inputValue('#notice'), '1 month');
  await second.page.close();

  const opt = await ctx.newPage();
  await opt.goto(`chrome-extension://${extId}/options.html`);
  await opt.waitForSelector('.ans');
  assert.equal(await opt.locator('.ans').count(), 2);
  await opt.locator('.ans .del').first().click();
  await opt.waitForTimeout(200);
  assert.equal((await worker.evaluate(() => chrome.storage.local.get('answers'))).answers.length, 1);
  await opt.close();
});

test('profile page: education and work-history lists save, including degree choice', async () => {
  await worker.evaluate(() => chrome.storage.local.set({ profile: { firstName: 'Ada', email: 'ada@example.com', school: 'Old School', degree: 'BSc' }, answers: [] }));
  const page = await ctx.newPage();
  await page.goto(`chrome-extension://${extId}/options.html`);
  await page.waitForSelector('#edu .entry');
  // Older single-school profiles are carried into the list, with "BSc" recognized as Bachelor's.
  assert.equal(await page.inputValue('#edu .entry [data-k=school]'), 'Old School');
  assert.equal(await page.inputValue('#edu .entry [data-k=degree]'), "Bachelor's");
  await page.click('#addEdu');
  const second = page.locator('#edu .entry').nth(1);
  await second.locator('[data-k=school]').fill('University of Texas at Austin');
  await second.locator('[data-k=degree]').selectOption("Master's");
  await second.locator('[data-k=endYear]').fill('2018');
  await page.locator('#jobs .entry [data-k=company]').fill('Engines Ltd');
  await page.locator('#jobs .entry [data-k=title]').fill('Staff Engineer');
  await page.click('#save');
  assert.match(await page.textContent('#saved'), /Saved/);
  const { profile } = await worker.evaluate(() => chrome.storage.local.get('profile'));
  assert.equal(profile.education.length, 2);
  assert.equal(profile.education[1].degree, "Master's");
  assert.equal(profile.education[1].endYear, '2018');
  assert.deepEqual(profile.jobs, [{ company: 'Engines Ltd', title: 'Staff Engineer', location: '', startYear: '', endYear: '' }]);
  // Bad year is refused.
  await page.locator('#jobs .entry [data-k=startYear]').fill('19');
  await page.click('#save');
  assert.match(await page.textContent('#saved'), /4 digits/);
  await page.close();
});
