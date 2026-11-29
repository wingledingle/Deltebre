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
  await page.waitForFunction(() => /Ready/.test(document.getElementById('resumeName').textContent));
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
    const { profile, resumeFile } = await chrome.storage.local.get(['profile', 'resumeFile']);
    const res = await chrome.scripting.executeScript({ target, func: (p, r) => window.__jobFill.run(p, r), args: [profile, resumeFile] });
    return res.map((r) => r.result);
  }, url);
  return { page, summary };
}

test('fills a Greenhouse-style page from the isolated content-script world', async () => {
  const { page, summary } = await fillViaExtension(`${base}/tests/fixtures/greenhouse.html`);
  assert.equal(await page.inputValue('#first_name'), 'Ada');
  assert.equal(await page.inputValue('#email'), 'ada@example.com');
  assert.equal(await page.$eval('#q3', (e) => e.options[e.selectedIndex].text), 'Yes');
  assert.equal(await page.$eval('#q4', (e) => e.options[e.selectedIndex].text), 'No');
  assert.equal(await page.$eval('#resume', (e) => e.files[0]?.name), 'Ada_CV.pdf');
  assert.equal(await page.$eval('#resume', (e) => e.files[0]?.size), 13);
  assert.equal(await page.evaluate(() => window.submitted), false);
  assert.ok(summary[0].filled >= 6);
  await page.close();
});

test('React state updates when filled from the isolated world', async () => {
  const { page } = await fillViaExtension(`${base}/tests/fixtures/react.html`);
  const s = await page.evaluate(() => window.reactState);
  assert.equal(s.firstName, 'Ada');
  assert.equal(s.email, 'ada@example.com');
  assert.equal(s.country, '');  // profile from the import has no country -> left alone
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
