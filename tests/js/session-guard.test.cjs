const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = readFileSync(join(__dirname, '../../static/assets/js/session-guard.js'), 'utf8');
const tick = () => new Promise(resolve => setImmediate(resolve));

function page(account = '42', supportsChannel = true) {
  const events = [];
  const window = new EventTarget();
  window.top = window;
  const document = new EventTarget();
  document.currentScript = {dataset: {account, home: '/', status: '/session/status/'}};
  document.documentElement = {hidden: false};
  document.body = {replaceChildren: () => events.push('cleared')};
  document.visibilityState = 'visible';
  window.location = {replace: url => events.push(url), href: '/data-list/4/'};
  if (supportsChannel) {
    window.BroadcastChannel = class {
      constructor() { window.channel = this; }
      postMessage(data) { events.push(data.account); }
      close() {}
    };
  }
  window.setInterval = (callback, period) => {
    window.poll = callback;
    assert.ok(period >= 60000);
  };
  window.account = account;
  window.fetch = async (url, options) => {
    events.push('check');
    window.options = options;
    window.url = url;
    if (window.offline) throw new Error('unavailable');
    return {ok: true, json: async () => ({account: window.account})};
  };
  vm.runInNewContext(source, {window, document});
  return {events, window, document};
}

test('signed out pages notify other tabs without polling', () => {
  const {events, window} = page('');
  assert.deepEqual(events, ['']);
  assert.equal(window.poll, undefined);
});

test('a different account notice needs server confirmation before clearing a page', async () => {
  const {events, window, document} = page();
  window.channel.onmessage({data: {account: '42'}});
  assert.deepEqual(events, ['42']);
  window.channel.onmessage({data: {account: ''}});
  await tick();
  assert.deepEqual(events, ['42', 'check']);
  assert.equal(window.options.cache, 'no-store');
  assert.equal(window.options.credentials, 'same-origin');
  assert.equal(window.url, '/session/status/');
  window.account = '99';
  window.channel.onmessage({data: {account: '99'}});
  await tick();
  assert.equal(document.documentElement.hidden, true);
  assert.deepEqual(events.slice(-2), ['cleared', '/']);
});

test('only visible tabs poll and a failed check can be retried on focus without a channel', async () => {
  const {events, window, document} = page('42', false);
  document.visibilityState = 'hidden';
  window.poll();
  assert.deepEqual(events, []);
  document.visibilityState = 'visible';
  window.offline = true;
  document.dispatchEvent(new Event('visibilitychange'));
  await tick();
  assert.deepEqual(events, ['check']);
  assert.equal(document.documentElement.hidden, false);
  window.offline = false;
  window.account = null;
  window.dispatchEvent(new Event('focus'));
  await tick();
  assert.deepEqual(events, ['check', 'check', 'cleared', '/']);
});

test('restoring a frozen page requests a fresh server permission check for that resource', () => {
  const {events, window, document} = page();
  window.dispatchEvent(Object.assign(new Event('pagehide'), {persisted: true}));
  assert.equal(document.documentElement.hidden, true);
  window.dispatchEvent(Object.assign(new Event('pageshow'), {persisted: true}));
  assert.equal(events.at(-1), '/data-list/4/');
});
