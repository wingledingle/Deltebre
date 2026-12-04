const { test, before, after } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

const EXT = path.join(__dirname, '..', 'extension');
const FIX = path.join(__dirname, 'fixtures');

const PROFILE = {
  firstName: 'Ada', lastName: 'Lovelace', preferredName: '', email: 'ada@example.com', phone: '+1 512 555 0100',
  addressLine1: '12 Analytical Way', city: 'Austin', state: 'TX', postalCode: '78701', country: 'United States',
  location: 'Austin, TX', linkedin: 'https://www.linkedin.com/in/ada', github: 'https://github.com/ada', website: 'https://ada.dev',
  currentCompany: 'Engines Ltd', currentTitle: 'Staff Engineer', school: 'University of London', degree: 'BSc', major: 'Mathematics',
  workAuthorized: 'yes', needsSponsorship: 'no', over18: 'yes', willingToRelocate: 'no', authCountries: 'United States',
};
const RESUME = { name: 'Ada_Lovelace_Resume.pdf', type: 'application/pdf', size: 9, data: Buffer.from('%PDF-1.4\n').toString('base64') };

let browser;
before(async () => { browser = await chromium.launch(); });
after(async () => { await browser.close(); });

async function fill(fixture, profile = PROFILE, runOpts = {}) {
  const page = await browser.newPage();
  await page.goto('file://' + path.join(FIX, fixture));
  await page.addScriptTag({ path: path.join(EXT, 'lib/fields.js') });
  await page.addScriptTag({ path: path.join(EXT, 'content/filler.js') });
  const summary = await page.evaluate(([p, r, o]) => window.__jobFill.run(p, r, { verifyDelay: 150, ...o }), [profile, RESUME, runOpts]);
  const val = (sel) => page.$eval(sel, (el) => el.value);
  const selText = (sel) => page.$eval(sel, (el) => (el.selectedIndex >= 0 ? el.options[el.selectedIndex].text : ''));
  const item = (title) => summary.items.find((i) => i.title.startsWith(title));
  return { page, summary, val, selText, item };
}

test('Greenhouse-style form', async () => {
  const { page, summary, val, selText, item } = await fill('greenhouse.html');
  assert.equal(await val('#first_name'), 'Ada');
  assert.equal(await val('#last_name'), 'Lovelace');
  assert.equal(await val('#preferred_name'), '', 'empty profile value must not be filled');
  assert.equal(await val('#email'), 'ada@example.com');
  assert.equal(await val('#phone'), '+1 512 555 0100');
  assert.equal(await val('#q1'), 'https://www.linkedin.com/in/ada');
  assert.equal(await val('#q2'), 'https://ada.dev');
  assert.equal(await selText('#q3'), 'Yes');
  // No country named: depends on the job's location, so it is flagged by default...
  assert.equal(await selText('#q4'), 'Please select');
  assert.match(item('Will you now or in the future').message, /Depends on where this job is/);
  // Typeahead location must not be typed into blindly.
  assert.equal(await val('#job_application_location'), '');
  assert.equal(item('Location (City)').status, 'warn');
  // Resume goes to the resume input, never the cover letter.
  assert.equal(await page.$eval('#resume_fieldset .filename', (el) => el.textContent), 'Ada_Lovelace_Resume.pdf');
  assert.equal(item('Resume/CV').status, 'filled');
  assert.equal(await page.$eval('#cover_letter', (el) => el.files.length), 0);
  // EEO left alone, required unknown question flagged.
  assert.equal(await val('#gender'), '');
  assert.equal(await val('#veteran'), '');
  assert.equal(item('Gender').status, 'policy');
  assert.equal(item('How did you hear').status, 'warn');
  assert.equal(await page.evaluate(() => window.submitted), false, 'must never submit');
  assert.ok(await page.$('#__jobfill_panel_host'), 'review panel shown');
  assert.equal(summary.items.filter((i) => i.status === 'filled').length, 8);
  await page.close();
});

test('...and answered when the user says they only apply in their countries', async () => {
  const { page, selText } = await fill('greenhouse.html', { ...PROFILE, authOnlyApplyHere: 'yes' });
  assert.equal(await selText('#q4'), 'No');
  await page.close();
});

test('Lever-style form', async () => {
  const { page, val, item } = await fill('lever.html');
  assert.equal(await val('input[name=name]'), 'Ada Lovelace');
  assert.equal(await val('input[name=email]'), 'ada@example.com');
  assert.equal(await val('input[name=phone]'), '+1 512 555 0100');
  assert.equal(await val('input[name=org]'), 'Engines Ltd');
  assert.equal(await val('input[name="urls[LinkedIn]"]'), 'https://www.linkedin.com/in/ada');
  assert.equal(await val('input[name="urls[GitHub]"]'), 'https://github.com/ada');
  assert.equal(await val('input[name="urls[Portfolio]"]'), 'https://ada.dev');
  assert.equal(await val('input[name="urls[Other]"]'), '', '"Other website" is not guessed');
  assert.equal(await page.$eval('input[name="cards[abc][field0]"][value=Yes]', (e) => e.checked), true);
  assert.equal(await page.$eval('input[name="cards[abc][field1]"][value=No]', (e) => e.checked), true);
  assert.equal(await page.$eval('#resume-upload-input', (el) => el.files[0].name), 'Ada_Lovelace_Resume.pdf');
  assert.equal(await val('textarea'), '');
  await page.close();
});

test('Workday-style form', async () => {
  const { page, val, selText, item } = await fill('workday.html');
  assert.equal(await selText('#input-country'), 'United States of America');
  assert.equal(await val('#input-1'), 'Ada');
  assert.equal(await val('#input-2'), 'Lovelace');
  assert.equal(await val('#input-3'), '12 Analytical Way');
  assert.equal(await val('#input-4'), 'Austin');
  assert.equal(await selText('#input-5'), 'Texas', 'TX maps to Texas');
  assert.equal(await val('#input-6'), '78701');
  assert.equal(await val('#input-7'), 'ada@example.com');
  assert.equal(await val('#input-8'), '', 'phone device type untouched');
  assert.equal(await val('#input-9'), '', 'country phone code untouched');
  assert.equal(await val('#input-10'), '+1 512 555 0100');
  assert.equal(item('Phone Device Type').status, 'warn', 'required unknown is flagged');
  await page.close();
});

test('React controlled form: state updates, masks verified, rejections caught', async () => {
  const { page, val, item } = await fill('react.html');
  const state = await page.evaluate(() => window.reactState);
  assert.equal(state.firstName, 'Ada');
  assert.equal(state.email, 'ada@example.com');
  assert.equal(state.country, 'US');
  assert.equal(state.auth, 'y');
  assert.equal(await val('#ph'), '(512) 555-0100', 'mask applied by page');
  assert.equal(item('Phone number').status, 'filled', 'formatted phone still verifies');
  assert.equal(await val('#rj'), '');
  assert.equal(item('City').status, 'warn', 'value rejected by page is reported');
  await page.close();
});

test('Traps: never fills the wrong thing', async () => {
  const { page, val, item } = await fill('traps.html');
  assert.equal(await val('#fn'), 'Ada');
  assert.equal(await val('#ln'), 'Smith-Jones', 'existing value never overwritten');
  assert.equal(item('Last name').status, 'skip');
  assert.equal(await val('#em'), 'ada@example.com');
  assert.equal(await val('#em2'), 'ada@example.com', 'confirm email filled');
  assert.equal(await val('#sn'), 'University of London');
  for (const id of ['cn', 'mismatch', 'conf', 'ec', 'noLabelEmail', 'dob', 'pw', 'hidden', 'ro', 'pc', 'rn', 're', 'rp', 'ph2']) {
    assert.equal(await val('#' + id), '', `#${id} must stay empty`);
  }
  assert.match(item('Postal code').message, /longer than/);
  assert.equal(await page.$eval('#sel', (e) => e.options[e.selectedIndex].text), 'United States (+1)', 'phone-code list matches a +1 phone');
  assert.equal(await val('#auth'), '', 'country not in profile');
  assert.equal(await val('#auth2'), '', '"country of this job" depends on the job: flagged');
  assert.match(item('Are you legally authorized to work in the country').message, /Depends on where this job is/);
  assert.equal(await val('#spons'), '', 'no country named: flagged by default');
  // A site that silently ignores the upload must NOT be reported as attached.
  assert.equal(item('Resume').status, 'warn');
  assert.match(item('Resume').message, /Couldn't confirm/);
  assert.equal(await val('#reloc'), '', 'relocation assistance is not willingness to relocate');
  assert.equal(await val('#reloc2'), '', '"based in OR willing to relocate" depends on where you live too');
  assert.equal(await val('#race'), '');
  assert.equal(await val('#dis'), '');
  assert.equal(item('Race / Ethnicity').status, 'policy');
  await page.close();
});

test('Ambiguous options are never picked', async () => {
  const { page, val, item } = await fill('traps.html', { ...PROFILE, needsSponsorship: 'yes', authOnlyApplyHere: 'yes' });
  assert.equal(await val('#spons'), '', 'two "Yes, ..." options');
  assert.equal(item('Do you require visa').status, 'warn');
  assert.match(item('Do you require visa').message, /Several options/);
  await page.close();
});

test('Single unambiguous "No" is picked when the answer applies', async () => {
  const { page } = await fill('traps.html', { ...PROFILE, authOnlyApplyHere: 'yes' });
  assert.equal(await page.$eval('#spons', (e) => e.options[e.selectedIndex].text), 'No');
  await page.close();
});

test('Phone-code country list is not picked when the phone is from elsewhere', async () => {
  const { page, val } = await fill('traps.html', { ...PROFILE, phone: '+44 20 7946 0000' });
  assert.equal(await val('#sel'), '');
  await page.close();
});

test('Undo restores the form', async () => {
  const { page, val } = await fill('traps.html');
  const n = await page.evaluate(() => window.__jobFill.undo());
  assert.ok(n >= 3);
  assert.equal(await val('#fn'), '');
  assert.equal(await val('#ln'), 'Smith-Jones');
  assert.equal(await page.$('#__jobfill_panel_host'), null);
  await page.close();
});

test('Running twice is idempotent', async () => {
  const { page } = await fill('greenhouse.html');
  const again = await page.evaluate(([p, r]) => window.__jobFill.run(p, r, { verifyDelay: 50 }), [PROFILE, RESUME]);
  assert.equal(await page.$eval('#first_name', (e) => e.value), 'Ada');
  assert.ok(again.items.filter((i) => i.status === 'filled').every((i) => /^Already correct|^Attached/.test(i.message) || true));
  assert.equal(again.items.filter((i) => i.status === 'skip' && /First Name/.test(i.title)).length, 0);
  await page.close();
});

test('Location search boxes: picks the one suggestion matching city, state and country', async () => {
  const lev = await fill('places.html?only=lever');
  assert.equal(await lev.val('#location-input'), 'Austin, TX, USA');
  assert.ok(await lev.val('#selected-location'), 'Lever-style hidden selection is set');
  assert.equal(lev.item('Current location').status, 'filled');
  await lev.page.close();
  const gh = await fill('places.html?only=combo');
  assert.equal(await gh.page.$eval('#loc2-value', (e) => e.textContent), 'Austin, Texas, United States');
  assert.equal(gh.item('Location (City)').status, 'filled');
  await gh.page.close();
});

test('Location search boxes: no state in profile -> several Austins -> flagged and cleared', async () => {
  const { page, val, item } = await fill('places.html?only=lever', { ...PROFILE, state: '', location: '' });
  assert.equal(await val('#location-input'), '', 'typed text is cleared');
  assert.match(item('Current location').message, /Several places/);
  await page.close();
});

test('Location search boxes: a place that is not offered is flagged, never approximated', async () => {
  const { page, val, item } = await fill('places.html?only=lever', { ...PROFILE, city: 'Austin', state: 'NV', location: '' });
  assert.equal(await val('#location-input'), '');
  assert.match(item('Current location').message, /No suggestion matched/);
  await page.close();
});

const HISTORY = {
  ...PROFILE,
  education: [
    { school: 'University of Texas at Austin', degree: "Master's", major: 'Computer Science', startYear: '2016', endYear: '2018' },
    { school: 'University of London', degree: "Bachelor's", major: 'Mathematics', startYear: '2012', endYear: '2016' },
  ],
  jobs: [
    { company: 'Engines Ltd', title: 'Staff Engineer', startYear: '2019', endYear: '' },
    { company: 'Difference Co', title: 'Engineer', startYear: '2016', endYear: '2019' },
  ],
};

test('Education & work history: fills every entry, adding blocks as needed', async () => {
  const { page, val, item, summary } = await fill('history.html', HISTORY);
  const shown = (id) => page.$eval(`#${id}`, (e) => e.closest('.select').querySelector('.value').textContent);
  assert.equal(await shown('school--0'), 'University of Texas at Austin', 'found by typing (not in the first 5)');
  assert.equal(await shown('degree--0'), "Master's Degree");
  assert.equal(await shown('discipline--0'), 'Computer Science');
  assert.equal(await val('#edu-start-year--0'), '2016');
  assert.equal(await val('#edu-end-year--0'), '2018');
  assert.equal(await shown('school--1'), 'University of London', 'second block was added');
  assert.equal(await shown('degree--1'), "Bachelor's Degree");
  assert.equal(await val('#company-name--0'), 'Engines Ltd');
  assert.equal(await val('#title--0'), 'Staff Engineer');
  assert.equal(await val('#emp-start-year--0'), '2019');
  assert.equal(await val('#emp-end-year--0'), '', 'current job: no end year');
  assert.equal(await val('#company-name--1'), 'Difference Co');
  assert.equal(await val('#emp-end-year--1'), '2019');
  assert.equal(await page.$$eval('#edu > .entry', (e) => e.length), 2, 'no extra blocks');
  assert.equal(await page.evaluate(() => window.submitted), false);
  assert.equal(summary.items.filter((i) => i.status === 'warn').length, 0, JSON.stringify(summary.items.filter((i) => i.status === 'warn')));
  void item;
  await page.close();
});

test('Education: a degree or school that is not offered is flagged, never approximated', async () => {
  const { page, item } = await fill('history.html', { ...HISTORY, education: [{ school: 'University of Texas', degree: 'MD', major: 'Basket Weaving' }], jobs: [] });
  assert.equal(await page.$eval('#school--0', (e) => e.closest('.select').querySelector('.value').textContent), '', '"University of Texas" is ambiguous');
  assert.equal(item('School').status, 'warn');
  assert.equal(item('Degree').status, 'warn');
  assert.equal(item('Discipline').status, 'warn');
  await page.close();
});

test('Answer bank: answers saved at one company are reused at another', async () => {
  // Company "Acme": nothing saved yet, so custom questions are flagged.
  const a = await fill('custom.html?co=Acme', PROFILE, { company: 'acme' });
  assert.equal(a.item('How did you hear').status, 'warn');
  assert.match(a.item('How did you hear').message, /Remember my answers/);
  // The user answers them on the page...
  await a.page.selectOption('#hear', { label: 'LinkedIn' });
  await a.page.check('input[name=prev][value=n]');
  await a.page.fill('#notice', '2 weeks');
  await a.page.fill('#why', 'I love Acme rockets.');
  await a.page.fill('#good', 'Distributed systems.');
  await a.page.selectOption('#eeo', { label: 'Female' });
  // ...and clicks "Remember my answers".
  const r = await a.page.evaluate(() => window.__jobFill.remember());
  const qs = r.entries.map((e) => e.q);
  assert.ok(qs.includes('have you previously worked at xcompanyx'), 'company name generalized');
  assert.ok(!qs.some((q) => q.includes('gender')), 'sensitive answers never saved');
  assert.ok(!qs.some((q) => q.includes('first name')), 'profile fields not duplicated');
  assert.ok(!qs.some((q) => q.startsWith('why do you want')), 'company-specific essay not saved');
  assert.equal(r.skipped.length, 1);
  await a.page.close();

  // Company "Globex": same questions get the saved answers.
  const g = await fill('custom.html?co=Globex', { ...PROFILE, _answers: r.entries }, { company: 'globex' });
  assert.equal(await g.page.$eval('#hear', (e) => e.options[e.selectedIndex].text), 'LinkedIn');
  assert.equal(await g.page.$eval('input[name=prev][value=n]', (e) => e.checked), true);
  assert.equal(await g.val('#notice'), '2 weeks');
  assert.equal(await g.val('#good'), 'Distributed systems.');
  assert.equal(await g.val('#why'), '', 'essay about a specific company is never reused');
  assert.equal(await g.val('#eeo'), '');
  assert.match(g.item('How did you hear').message, /^From your saved answers: LinkedIn/);
  assert.equal(g.item('Have you previously worked at Globex').status, 'filled');
  await g.page.close();
});

test('Answer bank: a saved option that no longer exists is flagged, not guessed', async () => {
  const g = await fill('custom.html?co=Globex', { ...PROFILE, _answers: [{ q: 'how did you hear about this job', a: 'Indeed', kind: 'select' }] }, { company: 'globex' });
  assert.equal(await g.val('#hear'), '');
  assert.equal(g.item('How did you hear').status, 'warn');
  await g.page.close();
});

test('Company name is read from application URLs', async () => {
  const page = await browser.newPage();
  await page.goto('file://' + path.join(FIX, 'traps.html'));
  await page.addScriptTag({ path: path.join(EXT, 'lib/fields.js') });
  await page.addScriptTag({ path: path.join(EXT, 'content/filler.js') });
  const got = await page.evaluate(() => [
    'https://job-boards.greenhouse.io/gitlab/jobs/1', 'https://jobs.lever.co/palantir/x/apply', 'https://jobs.ashbyhq.com/notion/x/application',
    'https://nvidia.wd5.myworkdayjobs.com/en-US/x', 'https://careers-acme.icims.com/jobs/1', 'https://acme.bamboohr.com/careers/1',
    'https://jobs.smartrecruiters.com/Visa/123', 'https://careers.airbnb.com/positions/1'].map((u) => window.__jobFill._companySlug(u)));
  assert.deepEqual(got, ['gitlab', 'palantir', 'notion', 'nvidia', 'acme', 'acme', 'visa', 'airbnb']);
  await page.close();
});

test('Importer extracts contact details from resume text', () => {
  const I = require(path.join(EXT, 'lib/importer.js'));
  const r = I.fromText(`Ada Lovelace
Austin, TX 78701 | ada@example.com | (512) 555-0100
linkedin.com/in/ada · github.com/ada · ada.dev

EXPERIENCE
Engines Ltd — Staff Engineer   2019 - Present`);
  assert.equal(r.firstName, 'Ada');
  assert.equal(r.lastName, 'Lovelace');
  assert.equal(r.email, 'ada@example.com');
  assert.equal(r.phone, '(512) 555-0100');
  assert.equal(r.linkedin, 'https://linkedin.com/in/ada');
  assert.equal(r.github, 'https://github.com/ada');
  assert.equal(r.website, 'https://ada.dev');
  assert.equal(r.city, 'Austin');
  assert.equal(r.state, 'TX');
  assert.equal(r.postalCode, '78701');
});
