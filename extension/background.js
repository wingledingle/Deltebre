import { fillTab } from './lib/inject.js';

chrome.commands.onCommand.addListener(async (command, tab) => {
  if (command !== 'fill-form' || !tab || !tab.id) return;
  try {
    const r = await fillTab(tab.id);
    chrome.action.setBadgeBackgroundColor({ color: r.warn ? '#d97706' : '#16a34a', tabId: tab.id });
    chrome.action.setBadgeText({ text: String(r.warn || r.filled), tabId: tab.id });
  } catch (e) {
    chrome.action.setBadgeBackgroundColor({ color: '#dc2626', tabId: tab.id });
    chrome.action.setBadgeText({ text: '!', tabId: tab.id });
  }
});

chrome.runtime.onInstalled.addListener(({ reason }) => {
  if (reason === 'install') chrome.runtime.openOptionsPage();
});
