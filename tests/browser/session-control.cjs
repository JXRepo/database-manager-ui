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
  await first.open('/');
  await checkLayout('landing');
  const resources = "performance.getEntriesByType('resource').map(e => new URL(e.name).pathname)";
  const trigger = "document.querySelector('[data-figure=example]')";
  assert.ok(await first.read(`!!${trigger} && !${trigger}.hidden`));
  assert.deepEqual((await first.read(resources)).filter(url => /private-example|study-curves|figure-files/.test(url)), []);
  await first.command('Network.setBlockedURLs', {urls: ['https://*', '*private-example.json']});
  await first.read(`${trigger}.click()`);
  await first.until("document.querySelector('#example-status').textContent.includes('retry')");
  assert.equal(await first.read("document.querySelector('#figure-dialog').open"), false);
  await first.command('Network.setBlockedURLs', {urls: ['https://*']});
  await first.read(`${trigger}.click()`);
  await first.until("document.querySelector('#figure-dialog').open");
  await checkLayout('landing-example');
  assert.deepEqual((await first.read(resources)).filter(url => !url.startsWith('/static/')), []);
  await first.read(`document.querySelector('#figure-include-note').click();
    document.querySelector('#figure-include-title').click()`);
  assert.match(await first.read("document.querySelector('.figure-paper svg').innerText || " +
    "[...document.querySelectorAll('.figure-paper text')].map(t=>t.textContent).join(' ')"), /Synthetic example/);
  await first.read("document.querySelector('.figure-close').click()");
  const checkFigure = require('./figure-export.cjs')({evaluate:first.read, send, command:first.command});
  await checkFigure('example', {save: true, csv: false, inspect(data) {
    assert.match(data.caption, /Synthetic example/);
    assert.match(data.caption, /6 pairs/);
    assert.match(data.key, /300 K/);
    assert.match(data.key, /350 K/);
    assert.ok(data.labels.includes('300 K') && data.labels.includes('350 K'));
    assert.ok(data.labels.some(label => label.includes('MPa')));
  }});

  for (const name of ['register', 'login', 'data-and-privacy']) {
    await first.open('/' + name + '/');
    await checkLayout(name);
    assert.ok(await first.read("!!document.querySelector('main a[href=\"/\"] .platform-mark')"));
    if (name === 'login') {
      assert.ok(await first.read("document.querySelector('#id_username').labels[0].getBoundingClientRect().width > 20"));
      await first.read("document.querySelector('.password-toggle').click()");
      assert.equal(await first.read("document.querySelector('#id_password').type"),'text');
      await first.read("window.dispatchEvent(new Event('pagehide'))");
      assert.equal(await first.read("document.querySelector('#id_password').type"),'password');
    }
  }
  await first.command('Network.setCookie', {
    name: process.env.SETUP_COOKIE_NAME, value: process.env.SETUP_SESSION, url: base,
  });
  await first.command('Page.navigate', {url: base + '/search/'});
  await first.ready('/settings/orcid/setup/');
  assert.equal(await first.read("!!document.querySelector('script[src*=upload-host]')"), false);
  await first.until("document.activeElement?.name === 'orcid_setup-username'");
  await first.command('Input.insertText', {text: 'new-researcher'});
  await checkLayout('orcid-setup');
  assert.equal(await first.read("document.querySelector('[name=orcid_setup-username]').value"), 'new-researcher');
  assert.ok(!(await first.read(resources)).includes('/upload/jobs/'));
  await first.read("document.querySelector('#orcidSetupModal .modal-footer form').requestSubmit()");
  await first.ready('/');
  await first.login();
  await first.open('/logout/');
  await checkLayout('confirm-logout');
  assert.ok(await first.read("!!document.querySelector('.account-brand .platform-mark')"));
  assert.ok(await first.read("!!document.querySelector('form[method=post][action=\"/logout/\"] button')"));
  await first.open('/settings/');
  assert.equal(await first.read("document.querySelector('.pc-footer a')?.pathname"), '/data-and-privacy/');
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
  await first.until("document.readyState === 'complete' && document.body.innerText.includes('Recovery email verified') && !document.querySelector('#recovery-code')");
  await first.open('/upload/');
  await checkLayout('upload');
  await first.read("document.querySelector('.upload-guide summary').click()");
  assert.equal(await first.read("document.querySelectorAll('.upload-guide li code').length"), 24);
  assert.ok(await first.read("document.querySelector('.upload-example[download]').href.endsWith('private-example.json')"));
  await checkLayout('upload-guide');
  await first.read("document.querySelector('.upload-guide summary').click()");
  for (const width of [1280, 1440, 1920]) {
    await first.command('Emulation.setDeviceMetricsOverride', {width, height: 900, deviceScaleFactor: 1, mobile: false});
    await first.until('innerWidth === ' + width);
    assert.ok(await first.read(`(() => {
      const label = document.querySelector('.pc-footer .footer-link a').getBoundingClientRect();
      const toggle = document.querySelector('.fair-assistant-toggle').getBoundingClientRect();
      const header = document.querySelector('.pc-header').getBoundingClientRect();
      const help = document.querySelector('[data-open-quick-start]').getBoundingClientRect();
      return toggle.top >= header.top && toggle.bottom <= header.bottom && toggle.right <= help.left &&
        label.top > toggle.bottom;
    })()`), 'The assistant must leave page content and the footer readable at ' + width);
  }

  await first.command('Emulation.setDeviceMetricsOverride', {width: 1280, height: 900, deviceScaleFactor: 1, mobile: false});
  await first.open('/share/');
  await checkLayout('incoming');
  assert.ok(await first.read("document.body.innerText.includes('Shared volume')"));
  assert.ok(await first.read("document.querySelector('#shared-with-me-panel tbody tr').getBoundingClientRect().height < 130"));
  assert.equal(await first.read("document.querySelector('.table-responsive').scrollWidth > document.querySelector('.table-responsive').clientWidth"),false);
  await first.read("document.querySelector('#sharing-history-tab').click()");
  await first.until("document.readyState === 'complete' && document.body.innerText.includes('Shared now')");
  await checkLayout('history');
  assert.ok(await first.read("document.querySelector('#sharing-history-panel tbody tr').getBoundingClientRect().height < 110"));
  await first.read("document.querySelector('#sharing-history-panel .share-user-badge summary').click()");
  assert.ok(await first.read("document.querySelector('#sharing-history-panel').innerText.includes('PrivateReader' + 'W'.repeat(130))"));
  await first.read(`document.querySelector('#sharing-history-panel a[href$="#sharing"]').click()`);
  await first.until("location.hash === '#sharing' && !!document.querySelector('.sharing-user-row')");
  await first.open('/notifications/');
  await checkLayout('notifications');
  assert.ok(await first.read("document.querySelector('.notification-item').getBoundingClientRect().height < 165"));
  await first.read("document.querySelector('.pc-header [aria-label^=Notifications]').click()");
  await first.until("document.querySelector('.dropdown-notification').checkVisibility()");
  await checkLayout('notification-menu');
  assert.ok(await first.read("document.querySelector('.dropdown-notification .card-body').getBoundingClientRect().height < 185"));
  await first.read("document.querySelector('.pc-header [aria-label^=Notifications]').click()");
  await first.read("document.querySelector('.trig-drp-search').click()");
  await first.until("document.activeElement?.name === 'keyword'");
  await first.read("document.activeElement.value='trial'; document.activeElement.form.requestSubmit()");
  await first.until("location.pathname === '/search/' && !!document.querySelector('#searchResultCount')");
  assert.equal(await first.read("document.querySelector('#id_keyword').value"),'trial');
  await checkLayout('quick-search');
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
  await first.until("document.readyState === 'complete' && document.body.innerText.includes('Only you can now access')");
  assert.equal(await first.read("!!document.querySelector('[name=confirm_private]')"), false);

  for (const [path, name, select, remaining] of [
    ['/data-list/', 'my-data', '#selectAllMyData', 4],
    ['/search/?keyword=trial', 'search', '#selectAllResults', 2],
  ]) {
    await first.command('Page.navigate', {url: base + path});
    await first.until("!!document.querySelector('" + select + "') && document.readyState === 'complete'");
    assert.equal(await first.read("document.querySelectorAll('.summary-access-badge').length"), 100);
    await first.read("document.querySelector('input[name=selected_objects]').click()");
    assert.ok(await first.read("document.querySelector('" + select + "').indeterminate"));
    assert.ok(await first.read("document.querySelector('.selection-compare').disabled"));
    await first.read("document.querySelectorAll('input[name=selected_objects]')[1].click()");
    assert.ok(await first.read("!document.querySelector('.selection-compare').disabled"));
    await first.read("document.querySelectorAll('input[name=selected_objects]')[60].scrollIntoView({block:'center',behavior:'instant'})");
    await checkLayout('selection-' + name);
    assert.ok(await first.read(`(() => {
      const bar = document.querySelector('.object-actions').getBoundingClientRect();
      const header = document.querySelector('.pc-header').getBoundingClientRect();
      return bar.top >= header.bottom - 1 && bar.top <= header.bottom + 14 && bar.height < 80;
    })()`), name + ' selection actions at row 61');
    await first.read("document.querySelector('.selection-clear').click()");
    assert.equal(await first.read("document.querySelectorAll('input[name=selected_objects]:checked').length"), 0);
    await first.read("document.querySelector('" + select + "').click()");
    assert.equal(await first.read("document.querySelectorAll('input[name=selected_objects]:checked').length"), 100);
    assert.ok(await first.read("document.querySelector('.selection-compare').disabled"));
    assert.equal(await first.read("document.querySelector('[data-graph-limit]').dataset.graphLimit"), '500');
    await first.read("document.querySelector('[data-graph-limit]').dataset.graphLimit='50'; " +
      "document.querySelector('input[name=selected_objects]').click()");
    assert.ok(await first.read("document.querySelector('[data-graph-limit]').disabled && " +
      "!document.querySelector('.selection-actions .btn-primary').disabled"));
    await first.read("document.querySelector('a[rel=next]').scrollIntoView({block:'center', behavior:'instant'})");
    await checkLayout('paged-' + name);
    await first.read("document.querySelector('a[rel=next]').click()");
    await first.until("location.search.includes('page=2') && document.readyState === 'complete'");
    assert.equal(await first.read("document.querySelectorAll('input[name=selected_objects]').length"), remaining);
    assert.equal(await first.read("document.querySelectorAll('input[name=selected_objects]:checked').length"), 0);
  }

  await first.open('/upload/');
  await first.read(`document.getElementById('file-input').focus()`);
  assert.ok(await first.read("document.querySelector('.file-upload-box').matches(':focus-within')"));
  await first.read(`(() => {
    const files = new DataTransfer();
    files.items.add(new File([${JSON.stringify(process.env.UPLOAD_SAMPLE)}], 'Copper_' + 'W'.repeat(160) + '.json'));
    files.items.add(new File(['{}'], 'remove.json'));
    files.items.add(new File(['{"title":"<b>Missing fields</b>"}'], 'incorrect.json'));
    document.body.dispatchEvent(new DragEvent('drop', {bubbles:true, cancelable:true, dataTransfer:files}));
    document.querySelectorAll('.file-remove-one')[1].click();
  })()`);
  assert.ok(await first.read("document.querySelector('#file-total').textContent.startsWith('2 files')"));
  await checkLayout('upload-batch');
  await first.read("document.getElementById('uploadForm').requestSubmit()");
  await first.until("document.querySelector('#upload-results .alert') && !document.querySelector('form[aria-busy=true]')");
  assert.deepEqual(await first.read("[...document.querySelectorAll('.selected-file-row')].map(e => e.dataset.state)"),
    ['uploaded', 'failed']);
  assert.ok(await first.read("document.querySelector('.selected-file-status').textContent.includes('Checked 2 / 2')"));
  assert.equal(await first.read("document.querySelector('#upload-results').innerHTML.includes('<b>Missing fields</b>')"), false);
  await checkLayout('upload-complete');
  await first.read("document.getElementById('upload-results').scrollIntoView({block:'start',behavior:'instant'})");
  await checkLayout('upload-feedback');
  await first.read("document.querySelector('#upload-results .alert-link').click()");
  await first.ready('/data-list/');
  assert.ok(await first.read("document.body.innerText.includes('Private copper 0')"));
  assert.ok(await first.read(`[...document.querySelectorAll('.summary-grid')].some(item =>
    item.innerText.includes('Private copper 0') && item.innerText.includes('copper-0') &&
    item.innerText.includes('Private'))`));
  await checkLayout('my-data-titles');
  const pair = await first.read(`[...document.querySelectorAll('input[name=selected_objects]')].slice(0, 2).map(e => e.value)`);
  await first.read("document.querySelectorAll('input[name=selected_objects]')[1].click(); " +
    "document.querySelector('input[name=selected_objects]').click()");
  assert.ok(await first.read("document.querySelector('.selection-reference').closest('.accordion-item')" +
    ".innerText.includes('Private copper 1')"));
  await checkLayout('compare-from-list');
  await first.read("document.querySelector('.selection-compare').click()");
  await first.until("document.querySelector('#study-workspace')?.dataset.panel === 'compare' && document.readyState === 'complete'");
  assert.deepEqual(await first.read("[...document.querySelectorAll('[data-study-pin]')].map(e => e.dataset.studyPin)"), pair);
  assert.equal(await first.read("document.querySelector('[data-reference=true]').dataset.studyPin"), pair[0]);
  assert.equal(await first.read("new URLSearchParams(location.search).get('curve_open')"), '0');
  await checkLayout('compare-arrival');
  await first.open('/data-list/');
  await first.read("document.querySelector('#my-data-find').value='copper-0'; " +
    "document.querySelector('#myDataFilterForm button[type=submit]').click()");
  await first.until("new URLSearchParams(location.search).get('find')==='copper-0' && document.readyState==='complete'");
  assert.equal(await first.read("document.querySelectorAll('input[name=selected_objects]').length"),1);
  assert.equal(await first.read("document.querySelector('input[name=selected_objects]').value"),pair[1]);
  await checkLayout('find-mine');
  await first.command('Page.navigate', {url:base + '/search/?keyword=unmatchedquery'});
  await first.until("document.readyState === 'complete' && document.body.innerText.includes('No matching data found')");
  await checkLayout('no-matches');

  // Try the same sample as the public preview, now through the actual private upload workflow.
  await first.open('/upload/');
  const practiceIds = await first.read(`(async () => {
    const link = document.querySelector('.upload-example[download]');
    const sample = await (await fetch(link.href)).blob();
    const another = await (await fetch(link.href)).json();
    const ids = [...JSON.parse(await sample.text()), ...another].map(record => record.identifier);
    const files = new DataTransfer();
    files.items.add(new File([sample], link.download, {type:'application/json'}));
    const input = document.getElementById('file-input');
    input.files = files.files;
    input.dispatchEvent(new Event('change', {bubbles:true}));
    document.getElementById('uploadForm').requestSubmit();
    return ids;
  })()`);
  assert.equal(new Set(practiceIds).size, 4);
  assert.ok(practiceIds.every(Boolean));
  await first.until("document.querySelector('#upload-results .alert-link') && !document.querySelector('form[aria-busy=true]')");
  await first.read("document.querySelector('#upload-results .alert-link').click()");
  await first.ready('/data-list/');
  const chooseExamples = `[...document.querySelectorAll('.accordion-item')].filter(row =>
    row.innerText.includes('Synthetic example') && row.innerText.includes('Private')).map(row => {
      const field = row.querySelector('.my-data-checkbox');
      field.click();
      return field.value;
    })`;
  const examples = await first.read(chooseExamples);
  assert.equal(examples.length, 2);
  await first.read("document.querySelector('.selection-compare').click()");
  await first.until("document.querySelector('#study-workspace')?.dataset.panel === 'compare' && document.readyState === 'complete'");
  assert.equal(await first.read("document.querySelector('.page-header h1').innerText"), 'Study');
  assert.match(await first.read("document.querySelector('.study-selection-heading').innerText"), /2 selected.*up to 4/);
  const summary = "document.querySelector('#study-curves > summary')";
  assert.match(await first.read(`${summary}.innerText`), /Show curves/);
  await first.read(`${summary}.click()`);
  await first.until("document.querySelector('#study-curves').dataset.loaded === 'true'");
  assert.match(await first.read(`${summary}.innerText`), /Hide curves/);
  assert.equal(await first.read("document.querySelector('#study-curves-overlay').disabled"), false);
  await first.read("document.querySelector('#study-curves-overlay').click(); " +
    "document.querySelector('#study-curves').scrollIntoView({block:'center', behavior:'instant'})");
  await checkLayout('practice-curves');
  await checkFigure('study-curves', {sample:'practice', save:true, csv:false, async inspect(data) {
    assert.match(data.key, /300 K/);
    assert.match(data.key, /350 K/);
    assert.doesNotMatch(data.caption + data.labels.join(' '), /Synthetic example/);
    assert.deepEqual(await first.read(`[...document.querySelectorAll('.figure-paper path')].map(path =>
      path.getAttribute('d').match(/[ML]/g).length)`), [6, 6]);
  }});
  await first.open('/data-list/');
  assert.deepEqual(await first.read(chooseExamples), examples);
  await first.read("window.confirm = msg => msg.includes('Delete 2 selected data objects'); " +
    "document.querySelector('#bulkDeleteMyDataButton').click()");
  await first.until("document.readyState === 'complete' && document.body.innerText.includes('Deleted 2 data object')");
  assert.equal(await first.read("document.body.innerText.includes('Synthetic example')"), false);
  assert.ok(await first.read("document.body.innerText.includes('Private copper 0')"));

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
  await other.until("document.readyState === 'complete' && document.body.innerText.includes('Other sessions signed out')");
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
