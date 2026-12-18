/* Draw in typographic points. The downloaded SVG has no page styles or HTML. */
(function () {
  'use strict';

  const dialog = document.querySelector('#figure-dialog');
  if (!dialog || !dialog.showModal || !window.FigureFiles) return;
  const find = selector => dialog.querySelector(selector);
  const paper = find('.figure-paper');
  const status = find('.figure-status');
  const caption = find('.figure-caption');
  const captionText = caption.querySelector('p');
  const copyCaption = caption.querySelector('button');
  const key = find('.figure-key');
  const zoom = find('#figure-zoom');
  const panel = find('#figure-panel');
  const originalNames = find('#figure-original-names');
  const family = 'Arial, Helvetica, sans-serif';
  const ink = '#182431', muted = '#405367', rule = '#ced9e1';
  const palette = ['#155f97', '#b44b12', '#08745b', '#774891'];
  const measure = document.createElement('canvas').getContext('2d');

  function luminance(channels) {
    const [r, g, b] = channels.map(v => v / 255).map(v =>
      v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
    return .2126 * r + .7152 * g + .0722 * b;
  }

  // Bake real grays into the file. No editor or printer needs to support SVG filters.
  function grayscale(svg) {
    const grays = new Map();
    for (const element of [svg, ...svg.querySelectorAll('[fill],[stroke]')]) {
      for (const attribute of ['fill', 'stroke']) {
        const color = element.getAttribute(attribute);
        if (!color || color === 'none') continue;
        if (!grays.has(color)) {
          measure.fillStyle = color;
          const channels = measure.fillStyle.match(/^#([a-f\d]{2})([a-f\d]{2})([a-f\d]{2})$/i);
          if (!channels) continue;
          const light = luminance(channels.slice(1).map(pair => parseInt(pair, 16)));
          const value = light <= .0031308 ? light * 12.92 : 1.055 * light ** (1 / 2.4) - .055;
          grays.set(color, '#' + Math.round(255 * value).toString(16).padStart(2, '0').repeat(3));
        }
        element.setAttribute(attribute, grays.get(color));
      }
    }
  }

  function clean(value) {
    return String(value).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/g, '�')
      .replace(/\s+/g, ' ').trim();
  }

  function length(text, size = 7, bold = false) {
    // Measure above the rendered size to reduce rounding errors in small labels.
    measure.font = `${bold ? 'bold ' : ''}${size * 4}px ${family}`;
    return measure.measureText(clean(text)).width / 4;
  }

  function wrap(text, width, size = 7, limit = Infinity) {
    const lines = [];
    let line = '';
    for (const word of clean(text).split(' ')) {
      if (line && length(line + ' ' + word, size) > width) {
        lines.push(line);
        line = '';
      }
      if (length(word, size) > width) {
        for (const char of word) {
          if (length(line + char, size) > width && line) {
            lines.push(line);
            line = '';
          }
          if (lines.length > limit) return lines;
          line += char;
        }
      } else line = line ? line + ' ' + word : word;
      if (lines.length > limit) return lines;
    }
    if (line) lines.push(line);
    return lines;
  }

  function element(tag, attributes = {}) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
    return node;
  }

  class Sheet {
    constructor(mm, figure, edits) {
      this.mm = mm;
      this.width = mm * 72 / 25.4;
      this.pad = 9;
      this.right = this.width - this.pad;
      this.inner = this.right - this.pad;
      this.labels = new Map();
      this.fixedLabels = new Set();
      this.edits = edits;
      this.includeNote = find('#figure-include-note').checked;
      this.originalNames = originalNames.checked;
      this.svg = element('svg', {width: mm + 'mm', 'font-family': family, fill: ink, role: 'img'});
      this.add('title').textContent = figure.title;
      this.description = this.add('desc');
      this.add('rect', {width: '100%', height: '100%', fill: '#fff'});
    }

    add(tag, attributes) {
      const node = element(tag, attributes);
      this.svg.append(node);
      return node;
    }

    text(x, y, value, size = 7, anchor = 'start', attributes = {}) {
      const node = this.add('text', {x, y, 'font-size': size, 'text-anchor': anchor, ...attributes});
      node.textContent = clean(value);
      return node;
    }

    line(x1, y1, x2, y2, stroke = ink, width = .6, attributes = {}) {
      this.add('line', {x1, y1, x2, y2, stroke, 'stroke-width': width, ...attributes});
    }

    rect(x, y, width, height, fill, attributes = {}) {
      this.add('rect', {x, y, width, height, fill, ...attributes});
    }

    paragraph(y, text, size = 6.7) {
      for (const line of wrap(text, this.inner - 2, size)) {
        this.text(this.pad, y, line, size, 'start', {fill: muted});
        y += size + 2.4;
      }
      return y;
    }

    heading(title, subheading) {
      const includeTitle = find('#figure-include-title').checked;
      this.description.textContent = clean(subheading || '');
      this.letter = /^[A-Za-z]$/.test(panel.value) ? panel.value : '';
      if (this.letter) this.text(this.pad, 16, this.letter, 10.5, 'start', {'font-weight': 700, fill: '#000'});
      if (includeTitle) this.text(this.pad + (this.letter ? 15 : 0), 16, title, 9.5, 'start', {'font-weight': 700});
      const start = includeTitle || this.letter ? 28 : 15;
      return subheading ? this.paragraph(start, subheading, 7) + 4 : start + 2;
    }

    setCaption(...sentences) {
      if (this.letter) sentences.unshift('(' + this.letter + ')');
      this.description.textContent = clean(sentences.filter(Boolean).join(' '));
    }

    // Long names may be keyed, never clipped or hidden behind a tooltip in print.
    label(code, source, width, maxLines = 2, size = 7, always = false) {
      const lines = wrap(source, width, size, maxLines);
      if (!always && !this.edits.has(code) && lines.length && lines.length <= maxLines) {
        this.fixedLabels.add(clean(source));
        return lines;
      }
      const label = clean(this.edits.get(code) ?? code);
      const valid = !!label && length(label, size) <= width;
      this.labels.set(code, {source, label, valid});
      return [valid ? label : code];
    }

    finish(bottom) {
      this.height = bottom + this.pad;
      this.heightMm = this.height * 25.4 / 72;
      this.svg.setAttribute('height', this.heightMm.toFixed(3) + 'mm');
      this.svg.setAttribute('viewBox', `0 0 ${this.width} ${this.height}`);
    }
  }

  function svgFile(svg) {
    return new Blob([new XMLSerializer().serializeToString(svg)], {type: 'image/svg+xml;charset=utf-8'});
  }

  async function raster(sheet) {
    const canvas = document.createElement('canvas');
    canvas.width = FigureFiles.pixels(sheet.mm, sheet.dpi);
    canvas.height = FigureFiles.pixels(sheet.heightMm, sheet.dpi);
    const copy = sheet.svg.cloneNode(true);
    copy.setAttribute('width', canvas.width);
    copy.setAttribute('height', canvas.height);
    const url = URL.createObjectURL(svgFile(copy));
    try {
      const image = new Image();
      image.src = url;
      await image.decode();
      const context = canvas.getContext('2d', {alpha: false});
      context.fillStyle = '#fff';
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      return await FigureFiles.png(canvas, sheet.dpi / .0254);
    } finally {
      URL.revokeObjectURL(url);
      canvas.width = canvas.height = 0;
    }
  }

  let current = null;
  let page = null;
  const edits = new Map();
  const buttons = Array.from(dialog.querySelectorAll('[data-file]'));

  function renderKey(keepInputs) {
    key.hidden = !page.labels.size;
    if (!keepInputs) {
      key.replaceChildren();
      if (key.hidden) return;
      const hint = document.createElement('p');
      hint.textContent = 'Edit the short labels for print. The original names stay here.';
      key.append(hint);
      for (const [code, item] of page.labels) {
        const label = document.createElement('label');
        const input = document.createElement('input');
        input.type = 'text';
        input.maxLength = 60;
        input.value = item.label;
        input.dataset.code = code;
        input.setAttribute('aria-label', 'Print label for ' + item.source);
        input.addEventListener('input', () => {
          edits.set(code, input.value);
          render(true);
        });
        const source = document.createElement('span');
        source.textContent = item.source;
        source.title = item.source;
        label.append(input, source);
        key.append(label);
      }
    }
    const used = new Set(page.fixedLabels);
    for (const input of key.querySelectorAll('input')) {
      const field = page.labels.get(input.dataset.code);
      const invalid = !field.valid || used.has(field.label);
      input.setAttribute('aria-invalid', String(invalid));
      used.add(field.label);
    }
  }

  function render(keepInputs = false) {
    const mm = Number(find('[name=figure_width]:checked').value);
    const sheet = new Sheet(mm, current, edits);
    status.textContent = '';
    try {
      current.draw(sheet);
      if (find('#figure-grayscale').checked) grayscale(sheet.svg);
      if (!(sheet.height > 0) || /(?:NaN|Infinity)/.test(sheet.svg.getAttribute('viewBox'))) {
        throw new Error('Invalid figure dimensions.');
      }
      page = sheet;
      paper.style.setProperty('--paper-ratio', sheet.width / sheet.height);
      paper.replaceChildren(page.svg);
      renderKey(keepInputs);
      page.dpi = (current.densities || [FigureFiles.dpi]).find(dpi => {
        const width = FigureFiles.pixels(mm, dpi), height = FigureFiles.pixels(page.heightMm, dpi);
        return Math.max(width, height) <= 8192 && width * height <= (current.pixelLimit || 24000000);
      });
      const tooLarge = !page.dpi;
      find('[data-file=png] span').textContent = tooLarge ? 'Size limit' : page.dpi + ' dpi';
      const width = FigureFiles.pixels(mm, page.dpi), height = FigureFiles.pixels(page.heightMm, page.dpi);
      const invalidLetter = !!panel.value && !sheet.letter;
      panel.setAttribute('aria-invalid', String(invalidLetter));
      const badLabel = invalidLetter || !!key.querySelector('[aria-invalid=true]');
      captionText.textContent = sheet.description.textContent;
      caption.hidden = !captionText.textContent;
      copyCaption.disabled = badLabel;
      find('.figure-size').textContent = `${mm} × ${page.heightMm.toFixed(1)} mm`
        + (tooLarge ? '' : `  ·  ${width} × ${height} px`);
      for (const button of buttons) {
        button.hidden = button.dataset.file === 'csv' && !page.table;
        button.disabled = badLabel || (button.dataset.file === 'png' && tooLarge);
      }
      if (invalidLetter) status.textContent = 'Enter one letter from A to Z or leave the panel letter blank.';
      else if (badLabel) status.textContent = 'Use a distinct, shorter label for each highlighted entry.';
      else if (tooLarge) status.textContent = 'This figure exceeds the PNG size limit. Save the vector SVG for full detail.';
      else if (page.heightMm > 180 || mm > 180) status.textContent = 'Large figure. Check the available space before placing it on the page.';
    } catch (error) {
      page = null;
      paper.replaceChildren();
      key.replaceChildren();
      captionText.textContent = '';
      caption.hidden = true;
      find('.figure-size').textContent = '';
      for (const button of buttons) button.disabled = true;
      status.textContent = 'Could not draw this figure. Close the preview and retry.';
      console.error(error);
    }
  }

  async function save(button) {
    const type = button.dataset.file;
    const figure = page;
    const filename = `${current.name}-${figure.mm}mm.${type}`;
    button.disabled = true;
    status.textContent = type === 'png' ? 'Rendering full resolution PNG…' : '';
    try {
      const blob = type === 'png' ? await raster(figure) : type === 'svg' ? svgFile(figure.svg)
        : new Blob(['\ufeff', FigureFiles.csv(figure.table)], {type: 'text/csv;charset=utf-8'});
      if (page !== figure) return;
      FigureFiles.download(blob, filename);
      // Browsers do not confirm a completed save to a page. Keep one explicit retry
      // for this exact file until the preview changes or closes.
      const again = document.createElement('button');
      again.type = 'button';
      again.className = 'figure-retry';
      again.textContent = 'Save again';
      again.addEventListener('click', () => FigureFiles.download(blob, filename));
      status.replaceChildren(type.toUpperCase() + ' download requested. ', again);
    } catch {
      if (page === figure) status.textContent = 'Unable to save this file. Retry or use another format.';
    } finally {
      if (page === figure) button.disabled = false;
    }
  }

  function open(figure) {
    current = figure;
    edits.clear();
    for (const [code, text] of Object.entries(figure.labels || {})) edits.set(code, text);
    panel.value = '';
    caption.open = false;
    find('#figure-heading').textContent = figure.title;
    find('.figure-scope').textContent = figure.scope;
    find('.figure-scope').classList.toggle('is-private', !!figure.private);
    find('.figure-note').textContent = figure.note;
    find('#figure-include-note').checked = true;
    find('#figure-include-title').checked = true;
    find('#figure-grayscale').checked = false;
    originalNames.parentElement.hidden = !figure.graph;
    originalNames.checked = false;
    const presets = figure.widths || [[85, 'Single column'], [180, 'Double column']];
    dialog.querySelectorAll('[name=figure_width]').forEach((input, i) => {
      const [width, label] = presets[i];
      input.value = width;
      input.nextSibling.textContent = label;
      input.nextElementSibling.textContent = width + ' mm';
      input.checked = (figure.width || presets[0][0]) === width;
    });
    render();
    dialog.showModal();
    setZoom(false);
    find('.figure-options').scrollTop = 0;
  }

  function setZoom(enlarged) {
    paper.classList.toggle('is-enlarged', enlarged);
    zoom.setAttribute('aria-pressed', String(enlarged));
    zoom.textContent = enlarged ? 'Fit preview' : 'Enlarge preview';
    paper.scrollTop = paper.scrollLeft = 0;
  }

  function button(id, title, action) {
    const trigger = document.createElement('button');
    trigger.className = 'figure-trigger';
    trigger.type = 'button';
    trigger.dataset.figure = id;
    trigger.textContent = 'Export';
    trigger.setAttribute('aria-label', 'Export ' + title);
    trigger.setAttribute('aria-haspopup', 'dialog');
    trigger.title = 'Preview and download ' + title;
    trigger.addEventListener('click', action);
    return trigger;
  }

  panel.addEventListener('input', () => render(true));
  for (const input of dialog.querySelectorAll('[name=figure_width], .figure-options-row [type=checkbox]')) {
    input.addEventListener('change', () => render());
  }
  for (const button of buttons) button.addEventListener('click', () => save(button));
  copyCaption.addEventListener('click', async () => {
    const figure = page;
    try {
      await navigator.clipboard.writeText(captionText.textContent);
      if (page === figure) status.textContent = 'Caption copied.';
    } catch {
      if (page !== figure) return;
      const range = document.createRange();
      range.selectNodeContents(captionText);
      const selection = getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      status.textContent = 'The caption is selected. Use your keyboard to copy it.';
    }
  });
  zoom.addEventListener('click', () => setZoom(!paper.classList.contains('is-enlarged')));
  find('.figure-close').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    if (dialog.open) return;
    current = page = null;
    edits.clear();
    status.replaceChildren();
    paper.replaceChildren();
    key.replaceChildren();
    captionText.textContent = '';
  });

  // Equal cells encode categorical pairs, including observed zero counts.
  function matrix(sheet, top, {x, y, counts, xName, yName, unit = 'Objects', numericAxes = false}) {
    const peak = Math.max(1, ...counts.flat());
    const rowWidth = Math.min(sheet.inner * .32, Math.max(44, length(yName) + 2, ...y.map(v => length(v) + 4)));
    const left = sheet.pad + rowWidth + 4;
    const dx = (sheet.right - left) / x.length;
    // Keep a number intact, even when adjacent coordinates differ only at the last digit.
    const vertical = numericAxes && x.some(name => length(name) > dx - 3 && length(name) <= 84);
    const columnWidth = vertical ? 84 : dx - 3;
    const rows = y.map((name, i) => sheet.label('Y' + (i + 1), name, rowWidth - 3, numericAxes ? 1 : 2));
    const cols = x.map((name, i) => sheet.label('X' + (i + 1), name, columnWidth, numericAxes ? 1 : 3));
    const dy = Math.min(sheet.mm === 85 ? 32 : 40, Math.max(23, Math.floor(142 / rows.length)));
    const labels = wrap(yName, rowWidth - 1);
    labels.forEach((value, i) => sheet.text(left - 5, top + i * 9, value, 7, 'end', {fill: muted}));
    const start = top + (labels.length - 1) * 9 + 6;
    const bottom = start + rows.length * dy;
    sheet.table = [[yName, xName, unit, 'Row label', 'Column label']];
    rows.forEach((lines, j) => {
      const cy = start + dy * (j + .5);
      lines.forEach((line, i) => sheet.text(left - 5, cy + 2.4 + (i - (lines.length - 1) / 2) * 9, line, 7, 'end'));
      cols.forEach((column, i) => {
        const count = counts[j][i];
        const fraction = count / peak;
        const shade = [226 - 206 * fraction, 240 - 158 * fraction, 247 - 122 * fraction].map(Math.round);
        const color = count === 0 ? '#f2f4f6' : 'rgb(' + shade.join(',') + ')';
        const light = luminance(shade);
        sheet.rect(left + dx * i, start + dy * j, dx, dy, color, {stroke: '#fff', 'stroke-width': 1});
        const size = length(count, 7.5, true) < dx - 1 ? 7.5 : 6;
        sheet.text(left + dx * (i + .5), cy + size * .34, count, size, 'middle',
          {fill: !count ? muted : light < .179 ? '#fff' : light < .27 ? '#000' : '#10263a', 'font-weight': count ? 700 : 400});
        sheet.table.push([y[j], x[i], count, lines.join(' '), column.join(' ')]);
      });
    });
    cols.forEach((lines, j) => {
      const cx = left + (j + .5) * dx;
      if (vertical) {
        sheet.text(0, 0, lines[0], 7, 'end', {transform: `translate(${cx + 2.4} ${bottom + 5}) rotate(-90)`});
      } else {
        lines.forEach((line, i) => sheet.text(cx, bottom + 10 + i * 9, line, 7, 'middle'));
      }
    });
    const end = vertical ? bottom + 17 + Math.max(...cols.map(lines => length(lines[0])))
      : bottom + 14 + Math.max(...cols.map(lines => lines.length)) * 9;
    const title = wrap(xName, sheet.right - left, 7.5);
    title.forEach((line, i) => sheet.text(left + dx * cols.length / 2, end + i * 10, line, 7.5, 'middle', {fill: muted}));
    return end + (title.length - 1) * 10 + 16;
  }

  window.FigureExport = {open, button, length, wrap, matrix, ink, muted, rule, palette};
})();
