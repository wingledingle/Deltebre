// Shared by the popup and the background worker: inject the filler into the active tab and run it.

export async function loadProfile() {
  const { profile = {}, resumeFile = null, answers = [] } = await chrome.storage.local.get(['profile', 'resumeFile', 'answers']);
  return { profile: { ...profile, _answers: answers }, resumeFile };
}

async function inject(target) {
  await chrome.scripting.executeScript({ target, files: ['lib/fields.js', 'content/filler.js'] });
  const { profile, resumeFile } = await loadProfile();
  return chrome.scripting.executeScript({
    target,
    func: (p, r) => (window.__jobFill ? window.__jobFill.run(p, r) : null),
    args: [profile, resumeFile],
  });
}

/**
 * Fill the given tab. Tries every frame (application forms are often embedded in an iframe);
 * if the extension lacks access to some frames, falls back to the main page and says so.
 */
export async function fillTab(tabId) {
  let results, iframeBlocked = false;
  try {
    results = await inject({ tabId, allFrames: true });
  } catch (e) {
    iframeBlocked = true;
    results = await inject({ tabId });
  }
  const frames = results.map((r) => r.result).filter(Boolean);
  return {
    iframeBlocked,
    filled: frames.reduce((n, f) => n + f.filled, 0),
    warn: frames.reduce((n, f) => n + f.warn, 0),
    skipped: frames.reduce((n, f) => n + f.skipped, 0),
    items: frames.flatMap((f) => f.items),
    frames: frames.length,
  };
}

export async function undoTab(tabId) {
  const res = await chrome.scripting.executeScript({
    target: { tabId, allFrames: true },
    func: () => (window.__jobFill ? window.__jobFill.undo() : 0),
  }).catch(() => chrome.scripting.executeScript({ target: { tabId }, func: () => (window.__jobFill ? window.__jobFill.undo() : 0) }));
  return res.reduce((n, r) => n + (r.result || 0), 0);
}
