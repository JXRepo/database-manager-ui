const assert = require('node:assert/strict');
const {mkdtempSync, readdirSync, readFileSync, writeFileSync, mkdirSync, rmSync} = require('node:fs');
const {join, resolve} = require('node:path');
const {tmpdir} = require('node:os');

module.exports = function checkFigures({evaluate, send, command}) {
  let lastClick = 0;
  async function file(type, retry = false) {
    const dir = mkdtempSync(join(tmpdir(), 'paper-figure-'));
    await send('Browser.setDownloadBehavior', {behavior: 'allow', downloadPath: dir});
    try {
      // Real user gestures are spaced apart. Chromium drops the eleventh rapid download.
      const gap = 150 - (Date.now() - lastClick);
      if (gap > 0) await new Promise(resolve => setTimeout(resolve, gap));
      // Exercise a real click, including a scrolled options pane and browser download activation.
      const point = await evaluate(`(() => {
        const button = document.querySelector('${retry ? '.figure-retry' : '[data-file="' + type + '"]'}');
        if (!button) return null;
        button.scrollIntoView({block:'nearest',behavior:'instant'});
        const box = button.getBoundingClientRect();
        const x = box.x + box.width / 2, y = box.y + box.height / 2;
        if (button.disabled || !button.contains(document.elementFromPoint(x,y))) return null;
        return {x,y};
      })()`);
      assert.ok(point, type + ' download button must be reachable');
      lastClick = Date.now();
      await command('Input.dispatchMouseEvent', {type:'mousePressed',button:'left',clickCount:1,...point});
      await command('Input.dispatchMouseEvent', {type:'mouseReleased',button:'left',clickCount:1,...point});
      for (let n = 0; n < 160; n++) {
        const name = readdirSync(dir).find(candidate => candidate.endsWith('.' + type));
        if (name) return readFileSync(join(dir, name));
        await new Promise(resolve => setTimeout(resolve, 50));
      }
      assert.fail('Missing ' + type + ' download: ' + await evaluate("document.querySelector('.figure-status').textContent"));
    } finally {
      await send('Browser.setDownloadBehavior', {behavior: 'default'});
      rmSync(dir, {recursive: true, force: true, maxRetries: 3});
    }
  }

  return async function check(key, {save = false, sample = key, csv = true, inspect, checkCSV} = {}) {
    const artifacts = process.env.PUBLICATION_ARTIFACT_DIR;
    if (artifacts) mkdirSync(artifacts, {recursive: true});
    await evaluate(`document.querySelector('[data-figure="${key}"]').click()`);
    assert.ok(await evaluate("document.querySelector('#figure-dialog').open"), key + ' opens a figure preview');
    if (sample === 'phase' || sample === 'overlay') {
      const marker = await evaluate(`(() => {
        const letter = document.querySelector('#figure-panel');
        const change = value => {letter.value = value; letter.dispatchEvent(new Event('input'))};
        change('b');
        document.querySelector('#figure-include-title').click();
        const text = document.querySelector('.figure-paper svg text').textContent;
        const enabled = () => !document.querySelector('[data-file=svg]').disabled;
        change('!');
        const blocked = !enabled();
        change('');
        document.querySelector('#figure-include-title').click();
        return {text,blocked,ready:enabled()};
      })()`);
      assert.deepEqual(marker, {text:'b',blocked:true,ready:true});
      const state = await evaluate(`(async () => {
        const details = document.querySelector('.figure-caption');
        details.open = true;
        const text = details.querySelector('p').textContent;
        const note = document.querySelector('#figure-include-note');
        note.click();
        const same = details.querySelector('p').textContent === text;
        note.click();
        let copied;
        Object.defineProperty(navigator, 'clipboard', {configurable:true, value:{
          writeText: async value => { copied = value; }
        }});
        try {
          details.querySelector('button').click();
          await Promise.resolve();
          navigator.clipboard.writeText = async () => { throw new Error('Unavailable'); };
          details.querySelector('button').click();
          await Promise.resolve();
          const selection = getSelection().toString();
          getSelection().removeAllRanges();
          return {text, same, copied, selection};
        } finally {
          delete navigator.clipboard;
          details.open = false;
        }
      })()`);
      assert.equal(state.copied, state.text);
      assert.equal(state.selection, state.text);
      assert.ok(state.same);
      assert.match(state.text, sample === 'phase' ? /13 public data objects/ : /A, C, D overlap/);
    }
    if (['phase', 'overlay', 'loading'].includes(sample)) {
      const state = await evaluate(String.raw`(() => {
        const svg = () => document.querySelector('.figure-paper svg');
        const initial = svg().getAttribute('height');
        const labels = () => Array.from(svg().querySelectorAll('text'), t => t.textContent);
        const original = labels();
        const omit = document.querySelector('#figure-include-title');
        const mono = document.querySelector('#figure-grayscale');
        omit.click();
        mono.click();
        const colors = [...svg().querySelectorAll('[fill],[stroke]')].flatMap(node =>
          ['stroke','fill'].map(name => node.getAttribute(name))).filter(color => color && color !== 'none');
        const result = {
          reduced: parseFloat(svg().getAttribute('height')) < parseFloat(initial),
          remaining: JSON.stringify(original.slice(1)) === JSON.stringify(labels()),
          gray:colors.every(color => /^#([0-9a-f]{2})\1\1$/i.test(color)),
          patterns: new Set([...svg().querySelectorAll('path')].map(node => node.getAttribute('stroke-dasharray'))).size,
        };
        omit.click();
        mono.click();
        return result;
      })()`);
      assert.ok(state.reduced && state.remaining && state.gray, JSON.stringify(state));
      if (sample === 'overlay') assert.equal(state.patterns,4);
    }
    if (sample === 'separate') {
      await evaluate(`document.querySelector('#figure-zoom').click();
        const label = document.querySelector('.figure-key input');
        label.value = 'B'; label.dispatchEvent(new Event('input'))`);
      assert.ok(await evaluate(`document.querySelector('[data-file=svg]').disabled`), 'Duplicate labels are flagged');
      await evaluate(`document.querySelector('#figure-zoom').click();
        const original = document.querySelector('.figure-key input');
        original.value = 'Ref'; original.dispatchEvent(new Event('input'))`);
      assert.match(await evaluate("document.querySelector('.figure-paper').textContent"), /Ref/);
    }
    for (const width of [85, 180]) {
      await evaluate(`document.querySelector('#figure-dialog input[value="${width}"]').click()`);
      assert.equal(await evaluate("!!document.querySelector('.figure-retry')"), false);
      const data = await evaluate(`(() => {
        const dialog = document.querySelector('#figure-dialog');
        const svg = dialog.querySelector('svg');
        if (!svg) return {error: dialog.innerText};
        const box = svg.viewBox.baseVal;
        const bounds = node => {
          const b = node.getBoundingClientRect(), page = svg.getBoundingClientRect();
          return {left:b.left - page.left, top:b.top - page.top,
            right:b.right - page.left, bottom:b.bottom - page.top, text:node.textContent};
        };
        const frame = bounds(svg);
        const text = [...svg.querySelectorAll('text')].map(bounds);
        const clip = text.filter(b => b.left < -0.5 || b.top < -0.5 ||
          b.right > frame.right + .5 || b.bottom > frame.bottom + .5);
        const collisions = [];
        for (const [i,a] of text.entries()) {
          for (const b of text.slice(i+1)) {
            if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1.5 &&
                Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1.5) collisions.push([a.text, b.text]);
          }
        }
        return {
          width: svg.getAttribute('width'), height: svg.getAttribute('height'), view: [box.width, box.height],
          labels: text.map(b=>b.text), clip, collisions, key: dialog.querySelector('.figure-key').innerText,
          caption: dialog.querySelector('.figure-caption p')?.textContent,
          description: svg.querySelector('desc')?.textContent,
          overflow: dialog.scrollWidth - dialog.clientWidth, status:dialog.querySelector('.figure-status').innerText,
          blocked: dialog.querySelector('[data-file=svg]').disabled, scope:dialog.querySelector('.figure-scope').innerText,
          minSize: Math.min(...[...svg.querySelectorAll('text')].map(t=>Number(t.getAttribute('font-size')))),
          html: !!svg.querySelector('foreignObject, a, script, style, image, [href], [onclick]'),
        };
      })()`);
      const label = sample + '-' + width;
      if (artifacts && (save || data.clip?.length || data.collisions?.length || data.error)) {
        const shot = await command('Page.captureScreenshot', {format:'png'});
        writeFileSync(resolve(artifacts, label + '-preview.png'), Buffer.from(shot.data, 'base64'));
      }
      assert.equal(data.error, undefined, label + ': ' + data.error);
      assert.equal(data.width, width + 'mm');
      assert.ok(Math.abs(data.view[0] * 25.4 / 72 - width) < .02);
      assert.ok(data.minSize >= 6 && data.labels.length >= 4, label);
      assert.ok(data.caption?.length > 30, label + ' needs a descriptive caption');
      assert.equal(data.description, data.caption);
      assert.doesNotMatch(data.caption, /hidden-private-marker|shared-record|localhost|copper response/i);
      if (sample === 'separate') assert.match(data.caption, /Ref/);
      if (sample === 'unit-mismatch') assert.match(data.caption, /MPa.*GPa/);
      assert.deepEqual(data.clip, [], label + ' text clipped: ' + JSON.stringify(data.clip));
      assert.deepEqual(data.collisions, [], label + ' labels overlap: ' + JSON.stringify(data.collisions));
      assert.ok(data.overflow <= 1 && !data.html && !data.blocked, label + ' ' + JSON.stringify(data));
      if (inspect) await inspect(data, width);
      if (save && (width === 85 || artifacts || key === 'loading')) {
        for (const type of csv ? ['svg', 'png', 'csv'] : ['svg', 'png']) {
          const source = await file(type);
          if (sample === 'example' && type === 'png' && width === 85) {
            const retry = await file(type, true);
            assert.ok(source.equals(retry), 'The retry saves the exact same rendered PNG');
          }
          if (artifacts) writeFileSync(resolve(artifacts, label + '.' + type), source);
          if (type === 'png') {
            assert.equal(source.readUInt32BE(16), Math.round(width * 600 / 25.4));
            const offset = source.indexOf('pHYs');
            assert.ok(offset > 0);
            assert.equal(source.readUInt32BE(offset + 4), 23622);
            assert.equal(source.readUInt32BE(offset + 8), 23622);
            assert.ok(source.length > 10000);
          } else {
            const output = source.toString('utf8');
            assert.doesNotMatch(output, /hidden-private-marker|shared-record|localhost|data-record-url/);
            if (type === 'svg') {
              assert.ok(output.includes('width="' + width + 'mm"'));
              assert.doesNotMatch(output, /<foreignObject|<style|<script|<image|href=|onload=/i);
              assert.ok(output.includes('<text'));
            } else {
              assert.ok(output.includes('\r\n'));
              if (checkCSV) checkCSV(output);
            }
          }
        }
      }
    }
    await evaluate("document.querySelector('.figure-close').click()");
    assert.equal(await evaluate("document.querySelector('#figure-dialog').open"), false);
  };
};
