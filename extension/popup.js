import { fillTab, undoTab, loadProfile } from './lib/inject.js';

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab;
}

async function init() {
  const { profile, resumeFile } = await loadProfile();
  const hasProfile = profile && (profile.email || profile.firstName);
  $('status').innerHTML = hasProfile
    ? `Profile: <b>${esc([profile.firstName, profile.lastName].filter(Boolean).join(' ') || profile.email)}</b>${resumeFile ? ` · resume: ${esc(resumeFile.name)}` : ' · <span class="warn-text">no resume file</span>'}`
    : '<span class="warn-text">No profile yet — set it up first.</span>';
  $('fill').disabled = !hasProfile;
}

$('fill').onclick = async () => {
  $('fill').disabled = true;
  $('summary').textContent = 'Filling…';
  $('items').innerHTML = '';
  try {
    const tab = await activeTab();
    const r = await fillTab(tab.id);
    $('iframe').hidden = !r.iframeBlocked;
    $('summary').innerHTML = `<p><b>${r.filled}</b> filled &amp; verified · <b class="warn-text">${r.warn}</b> need your attention · ${r.skipped} left unchanged</p>` +
      (r.frames === 0 ? '<p class="warn-text">No form fields found on this page.</p>' : '') +
      '<p class="muted">Nothing was submitted. Review every field before you submit.</p>';
    const order = { warn: 0, filled: 1, skip: 2, policy: 3 };
    r.items.sort((a, b) => order[a.status] - order[b.status]);
    $('items').innerHTML = r.items.map((i) => `<li class="${i.status}"><div class="t">${esc(i.title)}${i.required ? ' *' : ''}</div><div class="m">${esc(i.message || '')}</div></li>`).join('');
  } catch (e) {
    $('summary').innerHTML = `<p class="warn-text">Couldn't fill this page: ${esc(e.message || e)}</p><p class="muted">Chrome doesn't let extensions run on chrome:// pages or the Web Store.</p>`;
  } finally {
    $('fill').disabled = false;
  }
};

$('undo').onclick = async () => {
  const tab = await activeTab();
  const n = await undoTab(tab.id).catch(() => 0);
  $('summary').textContent = n ? `Cleared ${n} field(s).` : 'Nothing to undo.';
  $('items').innerHTML = '';
};

$('grant').onclick = async () => {
  const ok = await chrome.permissions.request({ origins: ['<all_urls>'] });
  if (ok) { $('iframe').hidden = true; $('summary').textContent = 'Access granted — click "Fill this page" again.'; }
};

$('opts').onclick = () => chrome.runtime.openOptionsPage();
init();
