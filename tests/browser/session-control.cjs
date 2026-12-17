const assert = require('node:assert/strict');
const {mkdirSync, readdirSync, readFileSync, writeFileSync} = require('node:fs');
const {join} = require('node:path');
const runChromium = require('./chromium.cjs');

const base = process.env.SESSION_TEST_URL;
assert.ok(['localhost', '127.0.0.1'].includes(new URL(base).hostname));

runChromium(async send => {
  async function tab(browserContextId) {
    const {targetId} = await send('Target.createTarget', {url: 'about:blank', browserContextId});
    const {sessionId} = await send('Target.attachToTarget', {targetId, flatten: true});
    const command = (method, params = {}) => send(method, params, sessionId);
    await command('Page.enable');
    await command('Network.enable');
    await command('Network.setBlockedURLs', {urls: ['https://*']});
    await command('Page.addScriptToEvaluateOnNewDocument', {source:
      "window.violations = []; document.addEventListener('securitypolicyviolation', e => violations.push(e.violatedDirective))"});
    const read = async expression => {
      const result = await command('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
      if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description);
      return result.result.value;
    };
    async function until(expression) {
      for (let index = 0; index < 180; ++index) {
        if (await read(expression)) return;
        await new Promise(done => setTimeout(done, 60));
      }
      throw new Error('Expected ' + expression + ', last page ' + await read('location.pathname'));
    }
    const ready = path => until("location.pathname === '" + path + "' && document.readyState === 'complete'");
    const open = async path => {
      await command('Page.navigate', {url: base + path});
      await ready(path);
      assert.deepEqual(await read('window.violations'), []);
    };
    async function login() {
      await open('/login/');
      await read("document.querySelector('#id_username').value='materials-browser';" +
        "document.querySelector('#id_password').value='Local Synthetic Quartz 51!';" +
        "document.querySelector('#id_password').form.requestSubmit()");
      await ready('/search/');
      await open('/settings/');
    }
    return {read, command, open, ready, login, until};
  }

  const first = await tab();
  async function checkLayout(name) {
    await first.read(`document.fonts.ready.then(() => new Promise(resolve =>
      requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))).then(() =>
        Promise.allSettled(document.getAnimations().filter(a =>
          Number.isFinite(a.effect?.getTiming().iterations)).map(a => a.finished))).then(() => true)`);
    assert.ok(await first.read('document.documentElement.scrollWidth <= innerWidth'));
    assert.ok(await first.read(`!document.querySelector('.pc-sidebar') ||
      document.querySelector('.pc-sidebar').getBoundingClientRect().right <=
      document.querySelector('.pc-container').getBoundingClientRect().left`), name + ' sidebar overlap');
    assert.deepEqual(await first.read('window.violations'), []);
    if (process.env.ACCOUNT_SCREENSHOT_DIR) {
      mkdirSync(process.env.ACCOUNT_SCREENSHOT_DIR, {recursive: true});
      const {data} = await first.command('Page.captureScreenshot', {format: 'png'});
      writeFileSync(join(process.env.ACCOUNT_SCREENSHOT_DIR, name + '.png'), Buffer.from(data, 'base64'));
    }
    assert.equal(await first.read('document.documentElement.lang'), 'en');
  }
  await first.command('Emulation.setDeviceMetricsOverride', {width: 1280, height: 900, deviceScaleFactor: 1, mobile: false});
  for (const name of ['register', 'login', 'data-and-privacy']) {
    await first.open('/' + name + '/');
    await checkLayout(name);
  }
  await first.login();
  for (const width of [1280, 1440, 1920]) {
    await first.command('Emulation.setDeviceMetricsOverride', {width, height: 900, deviceScaleFactor: 1, mobile: false});
    await first.until('innerWidth === ' + width);
    await checkLayout('settings-' + width);
    assert.ok(await first.read("document.body.innerText.includes('PrivateSynthetic')"));
    assert.ok(await first.read("!!document.querySelector('input[autocomplete=current-password]')"));
    for (const action of ['sign-out-others', 'recovery-email']) {
      const box = await first.read(`document.querySelector('form[action="/settings/${action}/"] button')
        .getBoundingClientRect().toJSON()`);
      assert.ok(box.right <= width && box.bottom <= 900, action + ' should stay above long profile values');
    }
  }

  await first.read("document.querySelector('button[name=action][value=send]').click()");
  await first.until("!!document.querySelector('#recovery-code') && document.readyState === 'complete'");
  await checkLayout('verify-email');
  const inbox = process.env.VERIFICATION_MAIL_DIR;
  const files = readdirSync(inbox);
  assert.equal(files.length, 1);
  const code = readFileSync(join(inbox, files[0]), 'utf8').match(/code is (\d{8})/)[1];
  await first.read("document.querySelector('#recovery-code').value=" + JSON.stringify(code) +
    "; document.querySelector('button[name=action][value=confirm]').click()");
  await first.until("document.body.innerText.includes('Recovery email verified') && !document.querySelector('#recovery-code')");
  await first.open('/upload/');
  await checkLayout('upload');
  for (const width of [1280, 1440, 1920]) {
    await first.command('Emulation.setDeviceMetricsOverride', {width, height: 900, deviceScaleFactor: 1, mobile: false});
    await first.until('innerWidth === ' + width);
    assert.ok(await first.read(`(() => {
      const label = document.querySelector('.pc-footer .footer-link span').getBoundingClientRect();
      const toggle = document.querySelector('.fair-assistant-toggle').getBoundingClientRect();
      return label.right + 8 <= toggle.left;
    })()`), 'The assistant must leave the footer readable at ' + width);
  }

  await first.command('Emulation.setDeviceMetricsOverride', {width: 1280, height: 900, deviceScaleFactor: 1, mobile: false});
  await first.open(process.env.PRIVATE_PATH);
  await first.read("document.querySelector('.sharing-panel').scrollIntoView({block:'center', behavior:'instant'})");
  await checkLayout('recipient-name');
  assert.equal(await first.read("document.body.innerText.includes('hidden@example.org')"), false);
  assert.ok(await first.read("document.querySelector('.sharing-user-row button').getBoundingClientRect().right <= innerWidth"));
  await first.open(process.env.PUBLIC_PATH);
  await first.read("document.querySelector('.sharing-panel summary').click(); " +
    "document.querySelector('.sharing-panel').scrollIntoView({block:'center', behavior:'instant'})");
  await checkLayout('withdraw-access');
  assert.ok(await first.read("!document.querySelector('[name=confirm_private]').form.checkValidity()"));
  await first.read("document.querySelector('[name=confirm_private]').click(); " +
    "document.querySelector('[name=confirm_private]').form.requestSubmit()");
  await first.until("document.body.innerText.includes('Only you can now access') && document.readyState === 'complete'");
  assert.equal(await first.read("!!document.querySelector('[name=confirm_private]')"), false);

  for (const [path, name, select, remaining] of [
    ['/data-list/', 'my-data', '#selectAllMyData', 4],
    ['/search/?keyword=trial', 'search', '#selectAllResults', 2],
  ]) {
    await first.command('Page.navigate', {url: base + path});
    await first.until("!!document.querySelector('" + select + "') && document.readyState === 'complete'");
    await first.read("document.querySelector('" + select + "').click()");
    assert.equal(await first.read("document.querySelectorAll('input[name=selected_objects]:checked').length"), 100);
    await first.read("document.querySelector('a[rel=next]').scrollIntoView({block:'center', behavior:'instant'})");
    await checkLayout('paged-' + name);
    await first.read("document.querySelector('a[rel=next]').click()");
    await first.until("location.search.includes('page=2') && document.readyState === 'complete'");
    assert.equal(await first.read("document.querySelectorAll('input[name=selected_objects]').length"), remaining);
    assert.equal(await first.read("document.querySelectorAll('input[name=selected_objects]:checked').length"), 0);
  }

  const other = await tab((await send('Target.createBrowserContext')).browserContextId);
  await other.login();
  await first.command('Page.bringToFront');
  await first.open('/data-list/');
  assert.ok(await first.read("document.body.innerText.includes('Synthetic private object')"));
  await first.read("window.confirm = () => { window.confirmationSeen = true; return false; };" +
    "document.querySelector('button[data-confirm-delete]:not([disabled])').click()");
  assert.equal(await first.read('window.confirmationSeen'), true);
  // Two independent browser windows can both be visible in headless mode.
  const second = await tab();
  await second.command('Page.bringToFront');
  await first.until('document.visibilityState === "hidden"');
  await other.command('Page.bringToFront');
  await other.read("document.querySelector('form[action=\"/settings/sign-out-others/\"]').requestSubmit()");
  await other.until("document.body.innerText.includes('Other sessions signed out')");
  await first.command('Page.bringToFront');
  await first.ready('/');
  assert.equal(await first.read("document.body.innerText.includes('Synthetic private object')"), false);

  await first.login();
  await second.command('Page.bringToFront');
  await second.open('/settings/');
  await second.read("document.querySelector('form[action=\"/logout/\"]').requestSubmit()");
  await second.ready('/');
  await first.ready('/');
  assert.equal(await first.read("document.body.innerText.includes('PrivateSynthetic')"), false);
  await other.command('Page.bringToFront');
  await other.open('/data-list/');
  assert.ok(await other.read("document.body.innerText.includes('Synthetic private object')"));
  console.log('Account pages, paged selections, private sharing, recovery email verification, sessions, cross tab logout, independent device access, cancelled deletion and desktop layouts passed.');
}).catch(error => {console.error(error); process.exitCode = 1;});
