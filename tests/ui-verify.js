// Re-verifies each UI finding from the independent review and refreshes screenshots.
const { chromium, devices } = require('playwright');
const OUT = process.argv[2], BASE = 'http://localhost:8000';
const results = [];
const check = (name, ok, detail = '') => { results.push({ name, ok, detail }); console.log(`${ok ? 'PASS' : 'FAIL'}  ${name} ${detail}`); };

(async () => {
  const b = await chromium.launch();
  const errors = [];
  const mk = async (opts) => {
    const c = await b.newContext(opts); const p = await c.newPage();
    p.on('pageerror', e => errors.push(e.message));
    p.on('console', m => m.type() === 'error' && errors.push(m.text()));
    return p;
  };
  const day = '2026-12-05';

  // ---------- desktop light
  let p = await mk({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2, colorScheme: 'light', timezoneId: 'America/Denver' });
  await p.goto(`${BASE}/?from=${day}&to=${day}`); await p.waitForSelector('article'); await p.waitForTimeout(2500);
  await p.screenshot({ path: OUT + '/01-desktop-day.png' });

  // month picker visible and inside viewport
  await p.click('text=Pick a date'); await p.waitForTimeout(500);
  const dlg = await p.$('[role=dialog][aria-label="Pick a date"]');
  const box = dlg && await dlg.boundingBox();
  check('Month picker opens and is fully visible', !!box && box.height > 250 && box.x >= 0 && box.x + box.width <= 1440, JSON.stringify(box));
  await p.screenshot({ path: OUT + '/05-month-picker.png' });
  const target = await p.$('[role=dialog] button[aria-label^="Thursday, December 10"]');
  if (target) { await target.click(); await p.waitForTimeout(800); }
  check('Picking a date navigates', p.url().includes('from=2026-12-10'), p.url());

  // keyboard: tab reaches cards and Enter opens drawer
  await p.goto(`${BASE}/?from=${day}&to=${day}`); await p.waitForSelector('article'); await p.waitForTimeout(1500);
  let n = 0, plain = false;
  for (; n < 120 && !plain; n++) {
    await p.keyboard.press('Tab');
    plain = await p.evaluate(() => !!document.activeElement?.closest('article') && document.activeElement.tagName === 'A');
  }
  check('Plain Tab eventually reaches an event card', plain, `after ${n} presses`);
  await p.goto(`${BASE}/?from=${day}&to=${day}`); await p.waitForSelector('article'); await p.waitForTimeout(1000);
  await p.keyboard.press('Tab');
  const skipTxt = await p.evaluate(() => document.activeElement?.textContent?.trim());
  await p.keyboard.press('Enter'); await p.waitForTimeout(300);
  let reached = false, k = 0;
  for (; k < 15 && !reached; k++) {
    await p.keyboard.press('Tab');
    reached = await p.evaluate(() => !!document.activeElement?.closest('article') && document.activeElement.tagName === 'A');
  }
  check('Skip link is the first Tab stop and reaches a card quickly', skipTxt === 'Skip to events' && reached, `skip="${skipTxt}", ${k} more presses`);
  if (reached) {
    await p.keyboard.press('Enter'); await p.waitForTimeout(800);
    check('Enter on a card opens the drawer', !!await p.$('[role=dialog][aria-modal=true]'));
    await p.keyboard.press('Escape'); await p.waitForTimeout(400);
    const back = await p.evaluate(() => document.activeElement?.closest('article') != null);
    check('Esc closes the drawer and restores focus to the card', back);
  }

  // date strip arrow keys
  await p.focus('[role=listbox] [aria-selected=true]');
  await p.keyboard.press('ArrowRight'); await p.waitForTimeout(600);
  check('ArrowRight on the date strip moves to the next day', p.url().includes('from=2026-12-06'), p.url());

  // back button closes drawer instead of reopening
  await p.goto(`${BASE}/?from=${day}&to=${day}`); await p.waitForSelector('article'); await p.waitForTimeout(1200);
  await p.click('article >> nth=1 >> h3 a'); await p.waitForTimeout(800);
  await p.screenshot({ path: OUT + '/03-detail-drawer.png' });
  await p.click('[aria-label=Close]'); await p.waitForTimeout(500);
  const urlAfterClose = p.url();
  await p.goBack(); await p.waitForTimeout(600);
  check('Closing drawer does not leave a Back entry that reopens it', !(await p.$('[role=dialog][aria-modal=true]')) && !urlAfterClose.includes('event='), urlAfterClose);

  // categories are OR
  const count = async (q) => p.evaluate(async (q) => (await (await fetch('/api/events?from=2026-12-05&to=2026-12-05' + q)).json()).dated_total, q);
  const m = await count('&category=Music'), c = await count('&category=Comedy'), mc = await count('&category=Music&category=Comedy');
  check('Two categories widen results (OR)', mc >= Math.max(m, c), `music=${m} comedy=${c} both=${mc}`);

  // free filter screenshot
  await p.goto(`${BASE}/?from=${day}&to=${day}&price=free`); await p.waitForSelector('article'); await p.waitForTimeout(1500);
  await p.screenshot({ path: OUT + '/02-desktop-free.png' });

  // sources
  await p.goto(`${BASE}/?view=sources`); await p.waitForSelector('table'); await p.waitForTimeout(800);
  await p.screenshot({ path: OUT + '/04-sources.png', fullPage: true });

  // API speed on a busy day
  const t = await p.evaluate(async () => { const t0 = performance.now(); await (await fetch('/api/events?from=2026-12-05&to=2026-12-05')).json(); return performance.now() - t0; });
  check('Busy-day API responds under 300 ms', t < 300, `${t.toFixed(0)} ms`);

  // ---------- dark weekend music
  let d = await mk({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2, colorScheme: 'dark' });
  await d.goto(`${BASE}/?from=2026-12-04&to=2026-12-06&category=Music`); await d.waitForSelector('article'); await d.waitForTimeout(2500);
  await d.screenshot({ path: OUT + '/06-dark-weekend-music.png' });

  // ---------- other time zones still show Denver days/times
  for (const tz of ['Asia/Tokyo', 'America/New_York']) {
    const z = await mk({ viewport: { width: 1280, height: 900 }, timezoneId: tz });
    await z.goto(`${BASE}/?from=${day}&to=${day}`); await z.waitForSelector('article'); await z.waitForTimeout(1200);
    const h1 = await z.textContent('h1');
    const apiFirst = await z.evaluate(async () => (await (await fetch('/api/events?from=2026-12-05&to=2026-12-05')).json()).events.find(e => !e.ongoing && !e.all_day));
    const cardTxt = await z.evaluate((id) => document.querySelector(`a[href*="event=${id}"]`)?.closest('article')?.innerText || '', apiFirst.id);
    const hh = +apiFirst.start.slice(11, 13), mm = apiFirst.start.slice(14, 16);
    const expect = `${hh % 12 || 12}${mm !== '00' ? ':' + mm : ''} ${hh >= 12 ? 'pm' : 'am'}`;
    check(`Viewer in ${tz} sees Denver date and wall-clock time`, h1.includes('December 5') && cardTxt.includes(expect), `h1="${h1.trim()}" expect "${expect}"`);
  }

  // ---------- mobile
  let mob = await mk({ ...devices['iPhone 13'] });
  await mob.goto(`${BASE}/?from=${day}&to=${day}`); await mob.waitForSelector('article'); await mob.waitForTimeout(2500);
  await mob.screenshot({ path: OUT + '/07-mobile.png' });
  await mob.click('text=Pick a date'); await mob.waitForTimeout(600);
  const mb = await (await mob.$('[role=dialog][aria-label="Pick a date"]'))?.boundingBox();
  check('Mobile month picker is a visible bottom sheet within the screen', !!mb && mb.y + mb.height <= 845 + 1 && mb.width <= 390, JSON.stringify(mb));
  await mob.screenshot({ path: OUT + '/09-mobile-month.png' });
  await mob.keyboard.press('Escape'); await mob.waitForTimeout(300);
  await mob.click('article >> nth=0 >> h3 a'); await mob.waitForTimeout(1000);
  await mob.screenshot({ path: OUT + '/08-mobile-detail.png' });
  const overflow = await mob.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  check('No horizontal overflow on phone', !overflow);

  check('No console/page errors', errors.length === 0, JSON.stringify(errors.slice(0, 5)));
  console.log(`\n${results.filter(r => r.ok).length}/${results.length} checks passed`);
  require('fs').writeFileSync(OUT + '/../ui-checks.json', JSON.stringify(results, null, 2));
  await b.close();
})();
