const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {mkdtempSync, rmSync, mkdirSync, readFileSync, writeFileSync, existsSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');

(async () => {
  const profile = mkdtempSync(join(tmpdir(), 'relationship-browser-'));
  const artifacts = process.env.RELATIONSHIP_ARTIFACT_DIR || join(tmpdir(), 'graph-workspace-qa');
  mkdirSync(artifacts, {recursive: true});
  const browser = spawn(process.env.CHROMIUM_BIN || '/usr/bin/chromium', [
    '--headless', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage',
    '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank',
  ], {stdio: ['ignore', 'ignore', 'pipe']});
  let socket;
  try {
    const address = await new Promise((resolve, reject) => {
      let logs = '';
      browser.on('error', reject);
      browser.on('exit', code => reject(new Error(`Chromium exited: ${code}`)));
      browser.stderr.on('data', chunk => {
        logs += chunk;
        const match = logs.match(/DevTools listening on (ws:\/\/\S+)/);
        if (match) resolve(match[1]);
      });
    });
    socket = new WebSocket(address);
    await once(socket, 'open');
    let nextId = 0;
    const pending = new Map();
    const exceptions = [];
    socket.addEventListener('message', event => {
      const message = JSON.parse(event.data);
      if (message.method === 'Runtime.exceptionThrown') exceptions.push(message.params.exceptionDetails);
      const request = pending.get(message.id);
      if (!request) return;
      pending.delete(message.id);
      if (message.error) request.reject(new Error(JSON.stringify(message.error)));
      else request.resolve(message.result);
    });
    const send = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
      const id = ++nextId;
      pending.set(id, {resolve, reject});
      socket.send(JSON.stringify({id, method, params, sessionId}));
    });
    const {targetId} = await send('Target.createTarget', {url: 'about:blank'});
    const {sessionId} = await send('Target.attachToTarget', {targetId, flatten: true});
    const command = (method, params = {}) => send(method, params, sessionId);
    const evaluate = async expression => {
      const result = await command('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
      if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
      return result.result.value;
    };
    async function until(expression) {
      for (let attempt = 0; attempt < 100; attempt++) {
        if (await evaluate(expression)) return;
        await new Promise(resolve => setTimeout(resolve, 50));
      }
      const state = await evaluate(`[location.pathname, location.hash, document.readyState, document.title]`);
      throw new Error(`Timed out: ${expression} at ${JSON.stringify(state)}`);
    }
    async function navigate(path) {
      const url = process.env.RELATIONSHIP_BASE_URL + path;
      await command('Page.navigate', {url});
      await until(`location.href === ${JSON.stringify(url)} && document.readyState === 'complete'
        && !!document.querySelector('.pc-content')`);
    }
    async function click(selector) {
      if (selector.startsWith('#graph-zoom') || selector === '#graph-focus' || selector.endsWith('.graph-path-hit')) {
        // Wait for font swaps and canvas resizing before measuring a small target.
        await evaluate('document.fonts.ready.then(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true)))))');
      }
      const point = await evaluate(`(() => {
        const element = document.querySelector(${JSON.stringify(selector)});
        element.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'});
        if (element instanceof SVGPathElement) {
          const middle = element.getPointAtLength(element.getTotalLength() / 2);
          const {x, y} = middle.matrixTransform(element.getScreenCTM());
          if (document.elementFromPoint(x, y) !== element) throw new Error('Graph connection is covered');
          return {x, y};
        }
        const box = element.getBoundingClientRect();
        return {x: box.left + box.width / 2, y: box.top + box.height / 2};
      })()`);
      await command('Input.dispatchMouseEvent', {type: 'mousePressed', button: 'left', clickCount: 1, ...point});
      await command('Input.dispatchMouseEvent', {type: 'mouseReleased', button: 'left', clickCount: 1, ...point});
    }
    async function screenshot(name, keepPosition = false) {
      if (!keepPosition) await evaluate(`window.scrollTo({top: 0, behavior: 'instant'})`);
      const capture = await command('Page.captureScreenshot', {format: 'png'});
      writeFileSync(join(artifacts, `${name}.png`), Buffer.from(capture.data, 'base64'));
    }
    async function downloaded(extension, graphPath = cases.sample, view = 'compact') {
      const object = new URL(graphPath, process.env.RELATIONSHIP_BASE_URL).searchParams.get('object');
      const path = join(artifacts, `data-${object}-relationships-${view}.${extension}`);
      return readDownload(path);
    }
    async function readDownload(path) {
      for (let attempt = 0; attempt < 100; attempt++) {
        if (existsSync(path) && !existsSync(path + '.crdownload')) return readFileSync(path);
        await new Promise(resolve => setTimeout(resolve, 50));
      }
      throw new Error(`Download missing: ${path}`);
    }
    async function layout(label) {
      const metrics = await evaluate(`(() => {
        const graph = document.querySelector('.graph-page');
        const viewport = graph.querySelector('.graph-canvas');
        const inspector = graph.querySelector('.relationship-inspector');
        const canvas = viewport?.getBoundingClientRect();
        const side = inspector?.getBoundingClientRect();
        return {
          documentWidth: document.documentElement.scrollWidth, width: innerWidth,
          viewportHeight: canvas?.height || 0,
          inspectorBesideGraph: !canvas || (side.left >= canvas.right - 1
            && Math.abs(side.top - canvas.top) < 1 && Math.abs(side.height - canvas.height) < 1),
          nodes: Array.from(graph.querySelectorAll('[data-node]')).filter(node => node.getClientRects().length).map(node => {
            const rect = node.querySelector('rect').getBoundingClientRect();
            const text = node.querySelector('.relationship-label').getBoundingClientRect();
            const previews = Array.from(node.querySelectorAll('.relationship-preview-item')).filter(item => item.getBoundingClientRect().height > 0);
            const caption = node.querySelector('.relationship-category').getBoundingClientRect();
            const access = node.querySelector(':scope > g')?.getBoundingClientRect();
            return {id: node.dataset.node, inside: text.left >= rect.left && text.right <= rect.right
              && text.top >= rect.top && text.bottom <= rect.bottom && caption.left >= rect.left && caption.right <= rect.right
              && (!node.dataset.recordAccess || (access && caption.right < access.left && access.right <= rect.right && access.top >= rect.top))
              && previews.every(item => {const box = item.getBoundingClientRect(); return box.left >= rect.left && box.right <= rect.right && box.bottom <= rect.bottom;})};
          }),
        };
      })()`);
      assert.ok(metrics.documentWidth <= metrics.width, `${label}: the page must not overflow horizontally`);
      assert.ok(metrics.viewportHeight === 0 || (metrics.viewportHeight >= 480 && metrics.viewportHeight <= 880),
        `${label}: the workspace gives the graph a large bounded canvas`);
      assert.ok(metrics.inspectorBesideGraph, `${label}: node details must remain beside the canvas`);
      assert.ok(metrics.nodes.every(node => node.inside), `${label}: labels must stay inside their nodes: ${JSON.stringify(metrics.nodes)}`);
    }

    await command('Page.enable');
    // Keep fragment navigation from moving the next pointer target during a click.
    await command('Emulation.setEmulatedMedia', {features:[{name:'prefers-reduced-motion',value:'reduce'}]});
    await command('Runtime.enable');
    await command('Network.enable');
    await command('Network.setBlockedURLs', {urls: ['https://*']});
    await command('Network.setCookie', {name: process.env.RELATIONSHIP_COOKIE_NAME,
      value: process.env.RELATIONSHIP_SESSION, url: process.env.RELATIONSHIP_BASE_URL, path: '/'});
    const cases = JSON.parse(process.env.RELATIONSHIP_CASES);
    await send('Browser.setDownloadBehavior', {behavior: 'allow', downloadPath: artifacts});
    for (const name of ['sample', 'large']) {
      const objectId = new URL(cases[name], process.env.RELATIONSHIP_BASE_URL).searchParams.get('object');
      for (const view of ['compact', 'detailed']) {
        for (const extension of ['png', 'svg']) rmSync(join(artifacts, `data-${objectId}-relationships-${view}.${extension}`), {force: true});
      }
    }
    for (const width of [1280, 1440, 1920]) {
      await command('Emulation.setDeviceMetricsOverride', {width, height: 1000, deviceScaleFactor: 1, mobile: false});
      await navigate(cases.detail);
      assert.equal(await evaluate(`!!document.querySelector('#detail-relationships')`), false,
        'The detail page links to the workspace instead of embedding it');
      await click('a[href="' + cases.sample + '"]');
      await until(`location.pathname === '/graph/' && document.readyState === 'complete'
        && !!document.querySelector('.graph-workspace')`);
      assert.equal(await evaluate('location.search'), new URL(cases.sample, process.env.RELATIONSHIP_BASE_URL).search);
      assert.equal(await evaluate(`document.querySelector('.pc-sidebar a[href="/graph/"]').getAttribute('aria-current')`), 'page');
      assert.equal(await evaluate(`document.querySelector('#detail-relationships').tagName`), 'SECTION');
      await layout(`sample-${width}`);
      assert.ok(await evaluate(`document.querySelector('.graph-workspace').getBoundingClientRect().bottom <= innerHeight`),
        'The initial canvas and its navigation help fit the desktop viewport');
      const before = await evaluate(`document.querySelector('.relationship-viewport').clientHeight`);
      await click('#graph-full-view');
      await until(`document.querySelector('.graph-expanded[open] .relationship-viewport')?.clientHeight > ${before} + 140`);
      await screenshot('full-view-' + width);
      await command('Input.dispatchKeyEvent', {type:'keyDown', key:'Escape', code:'Escape', windowsVirtualKeyCode:27});
      await command('Input.dispatchKeyEvent', {type:'keyUp', key:'Escape', code:'Escape', windowsVirtualKeyCode:27});
      await until(`!document.querySelector('dialog[open]') && document.activeElement?.id === 'graph-full-view'`);
      assert.equal(await evaluate("document.querySelector('.relationship-viewport').clientHeight"), before);
      await click('.relationship-node-model');
      assert.equal(await evaluate(`document.querySelectorAll('.relationship-info-item:not([hidden])').length`), 1);
      assert.match(await evaluate(`document.querySelector('.relationship-info-item:not([hidden])').innerText`), /Ferrite.*Uses elastic model/s);
      assert.equal(await evaluate(`document.querySelector('.relationship-node-model').getAttribute('aria-current')`), 'true');
      await evaluate(`document.querySelector('.relationship-node-software').focus()`);
      await command('Input.dispatchKeyEvent', {type: 'rawKeyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13});
      await command('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13});
      assert.match(await evaluate(`document.querySelector('.relationship-info-item:not([hidden])').innerText`), /DAMASK.*3\.0/s);
      await click('.relationship-node-output');
      assert.match(await evaluate(`document.querySelector('.relationship-info-item:not([hidden])').innerText`), /3 samples.*MPa.*Supplied/s);
      await screenshot(`sample-${width}`);
      await click('[data-graph-view="detailed"]');
      await layout(`detailed-${width}`);
      assert.equal(await evaluate(`document.querySelector('.relationship-node-output[aria-current="true"]') !== null`), true);
      assert.ok(await evaluate(`document.querySelector('.relationship-node-output .relationship-preview').getBoundingClientRect().height > 0`));
      await screenshot(`detailed-${width}`);
      await click('#graph-view-details');
      await until(`location.pathname === ${JSON.stringify(cases.detail)} && document.readyState === 'complete'`);
      assert.equal(await evaluate(`!!document.querySelector('#detail-relationships')`), false);
    }

    for (const width of [1280, 1440, 1920]) {
      await command('Emulation.setDeviceMetricsOverride', {width, height: 1000, deviceScaleFactor: 1, mobile: false});
      await navigate(cases.long);
      await layout(`long-labels-${width}`);
      assert.equal(await evaluate('window.graphInjection'), undefined);
      assert.equal(await evaluate(`document.querySelectorAll('.relationship-node-phase').length`), 12);
      await click('.relationship-node-creator');
      assert.ok(await evaluate(`document.querySelector('.relationship-info-item:not([hidden])').textContent.includes('WWW'.repeat(100))`));
      await screenshot(`long-labels-${width}`);
      await click('[data-graph-view="detailed"]');
      await layout(`detailed-long-${width}`);
      await click('#graph-field-mapping > summary');
      await layout(`long-field-mapping-${width}`);
      await evaluate(`document.querySelector('#graph-field-mapping a[href="#relationship-phase-11-info"]').focus()`);
      await command('Input.dispatchKeyEvent', {type: 'rawKeyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13});
      await command('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13});
      assert.equal(await evaluate(`document.querySelector('.relationship-node[aria-current="true"]').dataset.node`),
        'relationship-phase-11');
      await until(`(() => {
        const box = document.querySelector('.relationship-info-item:not([hidden]) h6').getBoundingClientRect();
        return box.top >= 0 && box.top < innerHeight;
      })()`);
      await navigate(cases.empty);
      assert.match(await evaluate(`document.querySelector('.relationship-empty').innerText`), /No related metadata/);
      await click('#graph-field-mapping > summary');
      assert.equal(await evaluate(`document.querySelectorAll('#graph-field-mapping tbody tr').length`), 1);
      await layout(`empty-${width}`);
      await screenshot(`empty-${width}`);
    }

    await command('Emulation.setDeviceMetricsOverride', {width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false});
    await navigate(cases.sample);
    const selectedId = `document.querySelector('.relationship-node[aria-current="true"]').dataset.node`;
    const selectedVisible = `(() => {
      const node = document.querySelector('.relationship-node[aria-current="true"]').getBoundingClientRect();
      const viewport = document.querySelector('.relationship-viewport').getBoundingClientRect();
      return node.left >= viewport.left && node.right <= viewport.right && node.top >= viewport.top && node.bottom <= viewport.bottom;
    })()`;
    await click('#graph-full-view');
    await click('#graph-find-tab');
    assert.equal(await evaluate('document.activeElement.id'), 'graph-node-query');
    await evaluate(`document.querySelector('#graph-node-kind').value = 'phase'; document.querySelector('#graph-node-kind').dispatchEvent(new Event('change'))`);
    await click('.graph-node-results li:not([hidden]) a');
    assert.match(await evaluate("document.querySelector('#graph-match-count').textContent"), /1 of 2/);
    await click('#graph-match-next');
    assert.equal(await evaluate(selectedId),'relationship-phase-1');
    assert.ok(await evaluate(selectedVisible));
    await screenshot('navigate-matches');
    await click('#graph-match-previous');
    assert.equal(await evaluate(selectedId),'relationship-phase-0');
    await click('#graph-match-clear');
    assert.equal(await evaluate("document.querySelector('#graph-matches').hidden"),true);
    await click('#graph-full-view');
    assert.ok(await evaluate(selectedVisible));
    await click('#graph-find-tab');
    await evaluate(`document.querySelector('#graph-node-query').value = '233000'; document.querySelector('#graph-node-query').dispatchEvent(new Event('input'))`);
    assert.match(await evaluate(`document.querySelector('#graph-node-count').innerText`), /^1 of /,
      'Node search includes individual parameter values');
    await evaluate(`document.querySelector('#graph-node-kind').value = 'phase'; document.querySelector('#graph-node-kind').dispatchEvent(new Event('change'))`);
    assert.equal(await evaluate(`document.querySelector('#graph-no-nodes').hidden`), false,
      'Type and text filters must match the same node');
    await click('#graph-clear-search');
    await evaluate(`document.querySelector('#graph-node-query').value = 'CUBIC elasticity'; document.querySelector('#graph-node-query').dispatchEvent(new Event('input')); document.querySelector('#graph-node-query').focus()`);
    await command('Input.dispatchKeyEvent', {type: 'rawKeyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13});
    await command('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13});
    assert.equal(await evaluate(selectedId), 'relationship-phase-0-model-0-elastic');
    assert.ok(await evaluate(selectedVisible), 'Search results center a readable node');
    const bookmark = await evaluate('location.pathname + location.search + location.hash');
    await click('.relationship-info-item:not([hidden]) .graph-connections a');
    assert.equal(await evaluate(selectedId), 'relationship-phase-0');
    await evaluate('history.back()');
    await until(`${selectedId} === 'relationship-phase-0-model-0-elastic'`);
    await navigate(cases.empty);
    await navigate(bookmark);
    assert.equal(await evaluate(selectedId), 'relationship-phase-0-model-0-elastic', 'A direct link restores the chosen node');
    assert.ok(await evaluate(selectedVisible));
    await click('#graph-focus');
    assert.equal(await evaluate(`document.querySelectorAll('.relationship-node:not(.is-muted)').length`), 2,
      'Model focus includes only the model and its own phase');
    await click('#graph-focus');
    assert.equal(await evaluate(`document.querySelectorAll('.relationship-node.is-muted').length`), 0);
    await click('#graph-zoom-in');
    const zoom = await evaluate(`parseInt(document.querySelector('#graph-zoom-reset').innerText)`);
    await click('#graph-zoom-out');
    assert.ok(await evaluate(`parseInt(document.querySelector('#graph-zoom-reset').innerText)`) < zoom);
    await click('#graph-fit');
    assert.ok(await evaluate(`(() => {
      const area = document.querySelector('.relationship-viewport').getBoundingClientRect();
      return Array.from(document.querySelectorAll('[data-node]')).every(node => {
        const box = node.getBoundingClientRect();
        return box.left >= area.left && box.right <= area.right && box.top >= area.top && box.bottom <= area.bottom;
      });
    })()`), 'Fit shows every node without cropping');
    await evaluate(`Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: async () => {throw new Error('Clipboard denied');}}})`);
    await click('#graph-copy-link');
    assert.equal(await evaluate(`document.querySelector('#graph-link-fallback').value`), process.env.RELATIONSHIP_BASE_URL + bookmark);
    assert.equal(await evaluate(`document.querySelector('#graph-link-fallback').hidden`), false);

    await click('#graph-focus');
    await click('.graph-download summary');
    await click('#graph-save-svg');
    const svgText = (await downloaded('svg')).toString('utf8');
    assert.match(svgText, /data-record-access="private"/);
    assert.match(svgText, />Private<\/text>/);
    assert.doesNotMatch(svgText, /tabindex=|data-object-pk=|aria-controls=|<foreignObject|href=|<script/);
    const exported = await evaluate(`(() => {
      const image = new DOMParser().parseFromString(${JSON.stringify(svgText)}, 'image/svg+xml');
      return {errors: image.querySelectorAll('parsererror').length, html: image.querySelectorAll('foreignObject').length,
        nodes: image.querySelectorAll('[data-node]').length, dimmed: image.querySelectorAll('.is-muted').length,
        labels: Array.from(image.querySelectorAll('[data-node]')).every(node => node.querySelector('title')?.textContent && node.querySelectorAll('text').length >= 2)};
    })()`);
    assert.deepEqual(exported, {errors: 0, html: 0, nodes: await evaluate(`document.querySelectorAll('[data-node]').length`), dimmed: 0, labels: true});
    await click('.graph-download summary');
    await click('#graph-save-png');
    const png = await downloaded('png');
    assert.equal(png.subarray(0, 8).toString('hex'), '89504e470d0a1a0a');
    const graphSize = await evaluate(`({width: document.querySelector('.relationship-svg').viewBox.baseVal.width, height: document.querySelector('.relationship-svg').viewBox.baseVal.height})`);
    assert.equal(png.readUInt32BE(16), graphSize.width * 2);
    assert.equal(png.readUInt32BE(20), graphSize.height * 2);
    assert.ok(png.indexOf('pHYs') > 0);
    await until(`document.querySelector('#graph-status').textContent.includes('downloaded as PNG')`);
    await screenshot('explorer-download');
    await click('.graph-download summary');
    await click('#graph-print');
    await until(`document.querySelector('#figure-dialog').open && document.querySelector('.figure-paper svg')`);
    assert.equal(await evaluate("document.querySelectorAll('.figure-paper .print-node').length"), exported.nodes);
    assert.equal(await evaluate("document.querySelector('.figure-paper svg').getAttribute('width')"), '180mm');
    assert.match(await evaluate("document.querySelector('.figure-scope').textContent"), /private/i);
    const printSource = "document.querySelector('.figure-paper svg').outerHTML";
    assert.doesNotMatch(await evaluate(printSource), /Alice Example|Two phase steel|relationship-demo|data-record-access=|Private/);
    assert.match(await evaluate(printSource), /Creator 1/);
    assert.match(await evaluate(printSource), /Ferrite/);
    assert.match(await evaluate("document.querySelector('.figure-key').innerText"), /Alice Example/);
    await evaluate("const alias = document.querySelector('.figure-key input'); " +
      "alias.value = 'Trial 3'; alias.dispatchEvent(new Event('input'))");
    await click('#figure-original-names');
    assert.match(await evaluate(printSource), /Alice Example/);
    await click('#figure-original-names');
    assert.match(await evaluate(printSource), /Trial 3/);
    assert.equal(await evaluate("document.querySelectorAll('.figure-paper [href], .figure-paper [data-object-pk], .figure-paper a, .figure-paper foreignObject').length"), 0);
    await screenshot('paper-graph');
    const paperFile = type => join(artifacts, 'object-graph-compact-180mm.' + type);
    for (const type of ['svg','png']) rmSync(paperFile(type), {force:true});
    await click('.figure-dialog [data-file=svg]');
    const paperSVG = (await readDownload(paperFile('svg'))).toString('utf8');
    assert.match(paperSVG, /width="180mm"/);
    assert.equal((paperSVG.match(/class="print-node"/g) || []).length, exported.nodes);
    assert.doesNotMatch(paperSVG, /data-object-pk=|href=|<script|<foreignObject|tabindex=/);
    assert.doesNotMatch(paperSVG, /Alice Example|Two phase steel|relationship-demo|data-record-access=|Private/);
    assert.match(paperSVG, /Trial 3/);
    assert.equal((paperSVG.match(/<title>/g) || []).length, 1, 'No hidden node or link titles');
    const density = await evaluate("parseInt(document.querySelector('.figure-dialog [data-file=png] span').textContent)");
    assert.ok([300,450,600].includes(density));
    await click('.figure-dialog [data-file=png]');
    await until("document.querySelector('.figure-status').textContent.includes('PNG download')");
    const paperPNG = await readDownload(paperFile('png'));
    assert.equal(paperPNG.readUInt32BE(16), Math.round(180 * density / 25.4));
    const header = paperPNG.indexOf('pHYs');
    assert.ok(header > 0);
    assert.equal(paperPNG.readUInt32BE(header + 4), Math.round(density / .0254));
    assert.ok(paperPNG.readUInt32BE(16) * paperPNG.readUInt32BE(20) <= 16000000);
    await click('.figure-close');
    await until("!document.querySelector('.figure-paper .print-node')");

    await evaluate(`window.graphViewContinuity = 'same document'`);
    const beforeMode = await evaluate(selectedId);
    await click('[data-graph-view="detailed"]');
    assert.equal(await evaluate('window.graphViewContinuity'), 'same document', 'View changes must not reload the graph');
    assert.equal(await evaluate(selectedId), beforeMode);
    assert.ok(await evaluate(selectedVisible));
    const detailedBookmark = await evaluate('location.pathname + location.search + location.hash');
    assert.ok(detailedBookmark.includes('view=detailed'));
    await evaluate('history.back()');
    await until(`document.querySelector('#detail-relationships').dataset.view === 'compact'`);
    assert.equal(await evaluate(selectedId), beforeMode);
    await evaluate('history.forward()');
    await until(`document.querySelector('#detail-relationships').dataset.view === 'detailed'`);
    await click('#graph-copy-link');
    assert.equal(await evaluate(`document.querySelector('#graph-link-fallback').value`), process.env.RELATIONSHIP_BASE_URL + detailedBookmark);
    await click('.graph-download summary');
    await click('#graph-save-svg');
    const detailedSVG = (await downloaded('svg', cases.sample, 'detailed')).toString('utf8');
    assert.ok(detailedSVG.includes('Uses elastic model'));
    const detailExport = await evaluate(`(() => {
      const document = new DOMParser().parseFromString(${JSON.stringify(detailedSVG)}, 'image/svg+xml');
      const model = document.querySelector('[data-node="relationship-phase-0-model-0-elastic"]');
      return {html: document.querySelectorAll('foreignObject').length, error: document.querySelectorAll('parsererror').length,
        values: model.textContent, height: Number(document.documentElement.getAttribute('height'))};
    })()`);
    assert.equal(detailExport.html, 0);
    assert.equal(detailExport.error, 0);
    assert.match(detailExport.values, /MPa/);
    assert.match(detailExport.values, /233000/);
    assert.ok(detailExport.height > graphSize.height, 'Detailed exports use the complete expanded geometry');
    await click('.graph-download summary');
    await click('#graph-save-png');
    const detailedPNG = await downloaded('png', cases.sample, 'detailed');
    assert.equal(detailedPNG.readUInt32BE(20), detailExport.height * 2);
    await click('.graph-download summary');
    await click('#graph-print');
    await until("document.querySelector('#figure-dialog').open");
    assert.doesNotMatch(await evaluate(printSource), /Trial 3|relationship-demo|Alice Example|Two phase steel/);
    assert.match(await evaluate(printSource), /233000/);
    await click('#figure-original-names');
    assert.match(await evaluate(printSource), /relationship-demo/);
    await click('.figure-close');
    await navigate(cases.empty);
    await navigate(detailedBookmark);
    assert.equal(await evaluate(`document.querySelector('#detail-relationships').dataset.view`), 'detailed');
    assert.equal(await evaluate(selectedId), beforeMode);
    assert.ok(await evaluate(selectedVisible));
    await click('.relationship-node-output');
    await click('.relationship-info-item:not([hidden]) .graph-source-link');
    await until(`location.hash === '#data-curves' && document.readyState === 'complete' && !!document.querySelector('#data-curves')`);
    await navigate(cases.sample);
    await click('.relationship-node-loading');
    await click('.relationship-info-item:not([hidden]) .graph-source-link');
    await until(`location.hash === '#data-loading' && document.readyState === 'complete' && !!document.querySelector('#data-loading')`);

    await navigate(cases.long);
    await click('#graph-zoom-reset');
    await evaluate(`const viewport = document.querySelector('.relationship-viewport'); viewport.scrollLeft = 150; viewport.scrollTop = 250`);
    const start = await evaluate(`(() => {const viewport = document.querySelector('.relationship-viewport'); const box = viewport.getBoundingClientRect(); return {x: box.left + 12, y: box.top + 12, left: viewport.scrollLeft, top: viewport.scrollTop};})()`);
    await command('Input.dispatchMouseEvent', {type: 'mousePressed', button: 'left', clickCount: 1, x: start.x, y: start.y});
    await command('Input.dispatchMouseEvent', {type: 'mouseMoved', button: 'left', buttons: 1, x: start.x - 50, y: start.y - 70});
    await command('Input.dispatchMouseEvent', {type: 'mouseReleased', button: 'left', clickCount: 1, x: start.x - 50, y: start.y - 70});
    const after = await evaluate(`({left: document.querySelector('.relationship-viewport').scrollLeft, top: document.querySelector('.relationship-viewport').scrollTop})`);
    assert.ok(after.left > start.left + 20 && after.top > start.top + 20, 'Dragging the background pans both axes');
    await command('Input.dispatchMouseEvent', {type: 'mouseWheel', x: start.x + 50, y: start.y + 50, deltaY: -80, deltaX: 0, modifiers: 2});
    await until(`parseInt(document.querySelector('#graph-zoom-reset').innerText) > 100`);
    await click('#graph-find-tab');
    await evaluate(`document.querySelector('#graph-node-query').value = 'Phase 11'; document.querySelector('#graph-node-kind').value = 'phase'; document.querySelector('#graph-node-query').dispatchEvent(new Event('input'))`);
    assert.match(await evaluate(`document.querySelector('#graph-node-count').innerText`), /^1 of /);
    await click('.graph-node-results li:not([hidden]) a');
    assert.equal(await evaluate(selectedId), 'relationship-phase-11');
    assert.ok(await evaluate(selectedVisible), 'The last phase in a large graph is brought into view');
    await screenshot('explorer-long-selected');

    await navigate(cases.large);
    await click('#graph-find-tab');
    await evaluate(`document.querySelector('#graph-node-query').value = 'Phase 79'; document.querySelector('#graph-node-kind').value = 'phase'; document.querySelector('#graph-node-query').dispatchEvent(new Event('input'))`);
    await click('.graph-node-results li:not([hidden]) a');
    assert.equal(await evaluate(selectedId), 'relationship-phase-79');
    assert.ok(await evaluate(selectedVisible));
    await click('#graph-focus');
    assert.ok(await evaluate(`parseInt(document.querySelector('#graph-zoom-reset').innerText) >= 75`),
      'Focusing a late phase must preserve readable zoom even when the record node is far away');
    assert.ok(await evaluate(selectedVisible));
    await screenshot('explorer-eighty-phases');
    await click('.graph-download summary');
    await click('#graph-save-png');
    const largePNG = await downloaded('png', cases.large);
    assert.equal(largePNG.readUInt32BE(20), 8192, 'Tall graphs use the bounded full-image height');
    await click('.graph-download summary');
    await click('#graph-print');
    await until(`document.querySelector('#figure-dialog').open`);
    assert.equal(await evaluate("document.querySelectorAll('.figure-paper .print-node').length"),
      await evaluate("document.querySelectorAll('.relationship-svg [data-node]').length"));
    assert.ok(await evaluate("document.querySelector('.figure-dialog [data-file=png]').disabled"));
    assert.match(await evaluate("document.querySelector('.figure-status').textContent"), /SVG/);
    await click('.figure-close');
    assert.ok(largePNG.readUInt32BE(16) * largePNG.readUInt32BE(20) <= 16000000);
    assert.ok(largePNG.readUInt32BE(16) > 1000, 'Full graph width survives focused-view export');

    for (const example of cases.examples) {
      await navigate(example.url + '&view=detailed');
      await click('.relationship-node-model');
      await layout(example.name);
      assert.equal(await evaluate(`parseInt(document.querySelector('#graph-zoom-reset').textContent) >= 100`), true,
        'Detailed cards start with readable text rather than shrinking their values');
      assert.match(await evaluate(`document.querySelector('.relationship-info-item:not([hidden])').textContent`), /Recorded model units/);
      assert.match(await evaluate(`document.querySelector('.relationship-node-model .relationship-preview').textContent`), /Recorded model units/);
      await screenshot(`example-${example.name}`);
    }

    const steel = cases.examples.find(example => example.name === '02_edge_compression_steel');
    const steelFile = join(__dirname, '../../example_json_files/boundary_condition_examples_20261008',
      steel.name + '.json');
    const expectedStrain = JSON.parse(readFileSync(steelFile, 'utf8')).total_strain.strain_11;
    await navigate(steel.url);
    const visibleCount = kind => evaluate(`Array.from(document.querySelectorAll('.relationship-node-' + ${JSON.stringify(kind)})).filter(node => node.getClientRects().length).length`);
    assert.equal(await visibleCount('series'), 0, 'Result groups start folded');
    assert.equal(await visibleCount('loading'), 0, 'Repeated loads start folded');
    assert.match(await evaluate(`document.querySelector('.relationship-count').innerText`), /4 folded groups/);
    await layout('steel-overview');
    await screenshot('steel-overview');
    await click('[data-node="relationship-stress"]');
    assert.equal(await visibleCount('series'), 7, 'Only the requested branch opens');
    await click('#graph-focus');
    assert.ok(await evaluate(`document.querySelector('[data-fold="loading"]').classList.contains('is-muted')`),
      'Focus dims folded cards outside the selected branch');
    await click('#graph-focus');
    await click('#graph-collapse-all');
    assert.equal(await visibleCount('series'), 0);
    await click('.graph-download summary');
    await click('#graph-save-svg');
    const completeSteel = (await downloaded('svg', steel.url)).toString('utf8');
    assert.equal((completeSteel.match(/data-node="/g) || []).length, 33);
    assert.doesNotMatch(completeSteel, /display:\s*none|graph-fold/);
    await click('[data-fold="loading"]');
    assert.equal(await visibleCount('loading'), 4);
    await click('#graph-collapse-group');
    assert.equal(await visibleCount('loading'), 0);
    await click('#graph-expand-all');
    assert.equal(await visibleCount('series'), 21);
    await click('[data-node="relationship-series-stress-stress_11"]');
    await click('#graph-collapse-group');
    assert.equal(await visibleCount('series'), 14, 'Only the stress branch closes');
    await click('#graph-collapse-all');
    await click('[data-fold="loading"]');
    await click('#graph-field-mapping > summary');
    assert.match(await evaluate(`document.querySelector('#graph-field-mapping').innerText`), /strain_11/);
    await evaluate(`document.querySelector('#graph-field-mapping').scrollIntoView({block: 'end', behavior: 'instant'})`);
    await screenshot('steel-field-mapping', true);
    await click('[data-node="relationship-loading-0"]');
    const activePanel = '.relationship-info-item:not([hidden])';
    assert.match(await evaluate(`document.querySelector('${activePanel} .graph-node-mapping').textContent`), /mechanical_BC/);
    await click('[data-node="relationship-total_strain"]');
    const seriesId = 'relationship-series-total_strain-strain_11';
    await click(`${activePanel} .graph-connections a[href="#${seriesId}-info"]`);
    assert.equal(await evaluate(selectedId), seriesId);
    const seriesText = await evaluate(`document.querySelector('${activePanel}').textContent`);
    assert.match(seriesText, /Has supplied series/);
    assert.match(seriesText, /total_strain.*strain_11/s);
    const attributes = await evaluate(`Object.fromEntries(Array.from(
      document.querySelectorAll('${activePanel} dl > div'), row => [
        row.querySelector('dt').textContent, row.querySelector('dd').textContent,
      ]))`);
    assert.equal(attributes.Samples, String(expectedStrain.length));
    assert.equal(attributes.Origin, 'Supplied');
    assert.equal(attributes['Recorded unit'], '1');
    assert.equal(await evaluate(`document.querySelectorAll('.relationship-edge[data-source="${seriesId}"]').length`), 0,
      'Numeric samples are attributes of their series');
    await evaluate(`document.querySelector('.graph-workspace').scrollIntoView({block: 'center', behavior: 'instant'})`);
    await screenshot('steel-strain-series', true);
    const exportedSeries = await evaluate(`(async () => {
      const link = [...document.querySelectorAll('a')].find(item => item.textContent.trim() === 'Object graph (JSON-LD)');
      const response = await fetch(link.href);
      if (!response.ok) throw new Error('Graph export failed: ' + response.status);
      const graph = await response.json();
      const series = graph['@graph'].find(node => node['@id'].endsWith('${seriesId}'));
      return {
        type: response.headers.get('Content-Type'), container: graph['@context'].samples['@container'],
        samples: series.samples, count: series.sampleCount,
      };
    })()`);
    assert.match(exportedSeries.type, /application\/ld\+json/);
    assert.equal(exportedSeries.container, '@list');
    assert.equal(exportedSeries.count, expectedStrain.length);
    assert.deepEqual(exportedSeries.samples, expectedStrain.map(value => value === 0 ? 0 : value),
      'JSON-LD keeps the complete series in recorded order');
    await navigate(steel.url + '#' + seriesId + '-info');
    assert.equal(await evaluate(selectedId), seriesId);
    assert.ok(await evaluate(selectedVisible));
    await click(activePanel + ' .graph-source-link');
    await until(`document.querySelector('#plot-x-select')?.value === 'total_strain.strain_11'`);

    await navigate(cases.derived);
    await click('[data-node="relationship-stress"]');
    const derivedId = 'relationship-series-stress-equivalent_stress';
    await click(`.relationship-edge[data-origin="Calculated"][data-target="${derivedId}"] + .graph-path-hit`);
    assert.equal(await evaluate(selectedId), derivedId);
    assert.equal(await evaluate(`document.querySelectorAll('#${derivedId}-info .graph-node-mapping .graph-input-link').length`), 6);
    assert.match(await evaluate(`document.querySelector('#${derivedId}-info .graph-node-mapping').innerText`), /Why are these connected.*Calculated/s);
    await screenshot('calculated-evidence', true);
    await navigate(cases.snapshots);
    await click('[data-node="relationship-software"]');
    assert.match(await evaluate(`document.querySelector('${activePanel}').textContent`), /Solver/);
    await click('[data-node="relationship-geometry-origin"]');
    assert.match(await evaluate(`document.querySelector('${activePanel}').textContent`), /Geometry generator.*2\.7/s);
    for (const index of [0, 1]) {
      await click(`[data-node="relationship-snapshot-${index}"]`);
      const snapshotText = await evaluate(`document.querySelector('${activePanel}').innerText`);
      assert.ok(snapshotText.includes(`microstructure[${index}]`));
      assert.match(snapshotText, /S_1234abcd/);
      assert.match(snapshotText, /Time point\s+0\b/);
      assert.match(snapshotText, /\bms\b/);
      assert.equal(await evaluate(`document.querySelectorAll('.relationship-edge[data-source="relationship-snapshot-${index}"]').length`), 0);
    }
    await evaluate(`document.querySelector('.graph-workspace').scrollIntoView({block: 'center', behavior: 'instant'})`);
    await screenshot('microstructure-snapshot', true);
    const snapshotExport = await evaluate(`(async () => {
      const graph = await (await fetch(document.querySelector('.graph-semantic-download').href)).json();
      const originalLink = [...document.querySelectorAll('${activePanel} a')].find(link => link.textContent.trim() === 'Download original JSON');
      const response = await fetch(originalLink.href);
      if (!response.ok) throw new Error('Original JSON download failed: ' + response.status);
      const original = await response.json();
      return {graph, original};
    })()`);
    const snapshots = snapshotExport.graph['@graph'].filter(node => node['@type'] === 'MicrostructureSnapshot');
    assert.deepEqual(snapshots.map(node => node.snapshotIndex), [0, 1]);
    assert.notEqual(snapshots[0]['@id'], snapshots[1]['@id']);
    const record = snapshotExport.graph['@graph'].find(node => node['@type'] === 'dcmitype:Dataset');
    assert.deepEqual(record.hasMicrostructureSnapshot, snapshots.map(node => ({'@id': node['@id']})));
    assert.equal(JSON.stringify(snapshotExport.graph).includes('0.123456789'), false);
    assert.deepEqual(snapshotExport.original.microstructure.map(item => item.voxels[0].orientation[0]),
      [0.123456789, 0.123456789]);

    await click('.pc-sidebar a[href="/graph/"]');
    await until(`location.pathname === '/graph/' && location.search === '' && document.readyState === 'complete'`);
    assert.equal(await evaluate(`!!document.querySelector('#detail-relationships')`), false);
    assert.equal(await evaluate(`!!document.querySelector('#collections-heading')`), true);
    assert.equal(await evaluate(`document.querySelector('#graph-start-scope').value`), 'all');
    await evaluate(`document.querySelector('#graph-start-scope').value = 'public';
      document.querySelector('#graph-start-query').value = 'Reference simulation'`);
    await click('.collection-find button');
    await until(`document.querySelector('.graph-scopes [aria-current]')?.dataset.scope === 'public'`);
    assert.deepEqual(await evaluate(`Array.from(document.querySelectorAll('.graph-object-option .graph-access'), n => n.textContent.trim())`),
      ['Public', 'Public']);
    await click('.graph-scopes [data-scope="shared"]');
    await until(`document.querySelector('.graph-scopes [aria-current]')?.dataset.scope === 'shared'`);
    assert.deepEqual(await evaluate(`Array.from(document.querySelectorAll('.graph-object-option .graph-access'), n => n.textContent.trim())`),
      ['Shared with me', 'Shared with me']);
    await click('.graph-object-option');
    await until(`!!document.querySelector('.graph-current-object .graph-access')`);
    assert.equal(await evaluate(`document.querySelector('.graph-current-object .graph-access').textContent.trim()`), 'Shared with me');
    await click('#graph-change-data');
    await until(`document.querySelector('.graph-scopes [aria-current]')?.dataset.scope === 'shared'`);
    await click('.graph-scopes [data-scope="mine"]');
    await until(`document.querySelector('.graph-scopes [aria-current]')?.dataset.scope === 'mine'`);
    assert.equal(await evaluate(`!!document.querySelector('.graph-object-bar')`), false);
    assert.equal(await evaluate(`document.querySelector('.graph-picker').textContent.includes('Inaccessible experiment')`), false);
    await navigate(cases.picker);
    for (const width of [1280, 1440, 1920]) {
      await command('Emulation.setDeviceMetricsOverride', {width, height: 1000, deviceScaleFactor: 1, mobile: false});
      await layout(`picker-${width}`);
      assert.equal(await evaluate(`document.querySelectorAll('.graph-object-option').length`), 25);
      assert.equal(await evaluate(`!!document.querySelector('.graph-welcome, .graph-object-bar, #graph-object')`), false);
      assert.ok(await evaluate(`document.querySelector('.graph-object-list').clientHeight <= 480`));
      assert.ok(await evaluate(`document.querySelector('.graph-picker').getBoundingClientRect().bottom <= innerHeight`));
      await screenshot(`picker-${width}`);
    }
    await click('.graph-object-pages a');
    await until(`location.search.includes('page=2') && document.readyState === 'complete'`);
    assert.match(await evaluate(`document.querySelector('.graph-object-pages').innerText`), /26–50 of 109/);
    await evaluate(`document.querySelector('#graph-query').value = 'steel uniaxial'`);
    await click('.graph-find-form button');
    await until(`location.search.includes('q=steel') && document.readyState === 'complete'`);
    assert.equal(await evaluate(`document.querySelectorAll('.graph-object-option').length`), 1);
    await click('.graph-object-option');
    await until(`location.search === ${JSON.stringify(new URL(cases.sample, process.env.RELATIONSHIP_BASE_URL).search)} && document.readyState === 'complete'`);
    await click('.relationship-node-model');
    await click('[data-graph-view="detailed"]');
    const currentNode = await evaluate(selectedId);
    await click('#graph-change-data');
    await until(`location.search.includes('choose=1') && document.readyState === 'complete'`);
    assert.equal(await evaluate(`!!document.querySelector('.graph-workspace')`), true,
      'Choosing another object must retain the current graph until submission');
    assert.equal(await evaluate(selectedId), currentNode);
    assert.equal(await evaluate(`document.querySelector('#detail-relationships').dataset.view`), 'detailed');
    await screenshot('change-data');
    await evaluate(`document.querySelector('#graph-query').value = 'Long names'`);
    await click('.graph-find-form button');
    await until(`location.search.includes('q=Long') && document.readyState === 'complete'`);
    assert.equal(await evaluate(selectedId), currentNode, 'Searching other records must retain the selected node');
    await click('.graph-object-option');
    await until(`new URL(location.href).searchParams.get('object') === ${JSON.stringify(new URL(cases.long, process.env.RELATIONSHIP_BASE_URL).searchParams.get('object'))} && document.readyState === 'complete'`);
    assert.equal(await evaluate(`document.querySelector('#detail-relationships').dataset.view`), 'detailed');
    assert.equal(await evaluate(`document.querySelectorAll('.relationship-node-phase').length`), 12);
    await navigate(cases.picker + '&q=unmatched');
    assert.match(await evaluate(`document.querySelector('.graph-picker-empty').innerText`), /No data objects match/);
    assert.equal(await evaluate(`!!document.querySelector('#graph-query')`), true);
    await screenshot('empty-picker');

    await navigate(cases.sample + '#relationship-software-info');
    await click('#relationship-software-info .graph-discover a[href*="rule=version"]');
    await until(`!!document.querySelector('.related-empty') && document.readyState === 'complete'`);
    await screenshot('related-empty');
    await click('#related-back');
    await until(`document.querySelector('.relationship-node[aria-current]')?.dataset.node === 'relationship-software'`);
    await click('#relationship-software-info .graph-discover a[href*="rule=software"]');
    await until(`!!document.querySelector('#related-graph') && document.readyState === 'complete'`);
    assert.equal(await evaluate(`document.querySelectorAll('.match-candidate').length`), 5);
    assert.equal(await evaluate(`document.querySelectorAll('.related-table tbody tr').length`), 25);
    assert.equal(await evaluate(`window.graphInjection`), undefined);
    assert.match(await evaluate(`document.querySelector('.related-evidence').innerText`), /force · static.*force · cyclic/s);
    for (const width of [1280, 1440, 1920]) {
      await command('Emulation.setDeviceMetricsOverride', {width, height: 1000, deviceScaleFactor: 1, mobile: false});
      assert.ok(await evaluate(`document.documentElement.scrollWidth <= innerWidth &&
        document.querySelector('.related-evidence').getBoundingClientRect().left >= document.querySelector('.related-canvas').getBoundingClientRect().right - 1`));
      await screenshot(`related-${width}`);
    }
    await click('.match-candidate:nth-child(2)');
    await until(`location.search.includes('focus=') && document.readyState === 'complete'`);
    await click('#related-pick');
    await until(`document.readyState === 'complete' && document.querySelectorAll('.related-selection [name="selected_objects"]').length === 2`);
    await click('.related-more');
    await click('#related-list nav a');
    await until(`location.search.includes('page=2') && document.readyState === 'complete'`);
    await click('.related-table tr:first-child td:last-child a');
    await until(`document.readyState === 'complete' && document.querySelectorAll('.related-selection [name="selected_objects"]').length === 3`);
    assert.equal(await evaluate(`new Set(Array.from(document.querySelectorAll('.match-candidate'), a => a.dataset.match)).size`), 5);
    await screenshot('related-selected');
    const savedMatches = await evaluate(`location.pathname + location.search`);
    await click('.related-selection [value="curves"]');
    await until(`document.querySelector('#study-curves')?.open && document.readyState === 'complete'`);
    assert.equal(await evaluate(`new URL(location.href).searchParams.get('compare').split(',').length`), 3);
    await navigate(savedMatches);
    await click('.graph-scopes [data-scope="public"]');
    await until(`document.querySelector('.graph-scopes [aria-current]')?.dataset.scope === 'public'`);
    assert.equal(await evaluate(`document.querySelectorAll('.match-candidate').length`), 1);
    assert.equal(await evaluate(`document.querySelectorAll('.related-selection [name="selected_objects"]').length`), 1);
    assert.match(await evaluate(`document.querySelector('.related-source-notice').innerText`), /source is private/);
    assert.equal(await evaluate(`document.querySelector('.match-source .graph-access').textContent.trim()`), 'Private');
    assert.equal(await evaluate(`document.querySelector('.match-candidate .graph-access').textContent.trim()`), 'Public');
    await screenshot('related-public');
    await click('#related-explore');
    await until(`document.querySelector('.relationship-node[aria-current]')?.dataset.node === 'relationship-software'`);
    assert.equal(await evaluate(`document.querySelector('[data-kind="record"]').dataset.recordAccess`), 'public');
    assert.equal(await evaluate(`new URL(location.href).searchParams.get('scope')`), 'public');
    await layout('public with long title');
    await evaluate(`Object.defineProperty(navigator, 'clipboard', {configurable: true,
      value: {writeText: async value => {window.copiedGraphLink = value;}}})`);
    await click('#graph-copy-link');
    await until(`!!window.copiedGraphLink`);
    assert.equal(new URL(await evaluate('window.copiedGraphLink')).searchParams.get('scope'), 'public');
    await navigate(cases.sample + '&choose=1&scope=mine&q=steel');
    await evaluate(`Object.defineProperty(navigator, 'clipboard', {configurable: true,
      value: {writeText: async value => {window.copiedGraphLink = value;}}})`);
    await click('#graph-copy-link');
    await until(`!!window.copiedGraphLink`);
    const sharedURL = new URL(await evaluate('window.copiedGraphLink'));
    assert.deepEqual([...sharedURL.searchParams.keys()], ['object']);
    await command('Emulation.setScriptExecutionDisabled', {value: true});
    await navigate(cases.picker);
    await evaluate(`document.querySelector('#graph-query').value = 'steel uniaxial'`);
    await click('.graph-find-form button');
    await until(`location.search.includes('q=steel') && document.readyState === 'complete'`);
    await click('.graph-object-option');
    await until(`location.search === ${JSON.stringify(new URL(cases.sample, process.env.RELATIONSHIP_BASE_URL).search)} && document.readyState === 'complete'`);
    await click('.relationship-node-model');
    assert.ok(await evaluate(`location.hash.endsWith('-info')`), 'Native links must reach relationship details without JavaScript');
    assert.match(await evaluate(`document.querySelector(location.hash).innerText`), /Cubic elasticity.*Ferrite/s);
    assert.ok(await evaluate(`document.querySelector(location.hash).getBoundingClientRect().height > 0`));
    await click('[data-graph-view="detailed"]');
    await until(`location.search.includes('view=detailed') && document.readyState === 'complete'`);
    assert.ok(await evaluate(`document.querySelector('.relationship-node-model .relationship-preview').getBoundingClientRect().height > 0`));
    await layout('native-detailed');
    await screenshot('without-javascript');
    await click('#relationship-software-info .graph-discover a[href*="rule=software"]');
    await until(`!!document.querySelector('#related-pick') && document.readyState === 'complete'`);
    await click('.graph-scopes [data-scope="shared"]');
    await until(`document.querySelector('.graph-scopes [aria-current]')?.dataset.scope === 'shared'`);
    assert.equal(await evaluate(`document.querySelectorAll('.match-candidate').length`), 1);
    assert.equal(await evaluate(`document.querySelector('.match-candidate .graph-access').textContent.trim()`), 'Shared with me');
    await click('#related-pick');
    await until(`document.readyState === 'complete' && document.querySelectorAll('.related-selection [name="selected_objects"]').length === 2`);
    await click('.related-selection [value="save"]');
    await until(`document.querySelector('#collection-save-panel')?.open && document.readyState === 'complete'`);
    assert.deepEqual(exceptions, []);
    console.log(`Graph browser checks passed for 109 objects, ${cases.examples.length} uploaded examples and three desktop widths. Covered folded groups, calculated inputs, related data, selections across pages, curve navigation, full SVG, PNG and JSON-LD exports, history, keyboard and native links without JavaScript.`);
    console.log(`Screenshots: ${artifacts}`);
  } finally {
    socket?.close();
    if (browser.exitCode === null) {
      const exited = once(browser, 'exit');
      browser.kill('SIGTERM');
      await exited;
    }
    rmSync(profile, {recursive: true, force: true});
  }
})().catch(error => {console.error(error); process.exitCode = 1;});
