import {TENSOR_COMPONENTS, isTensorNumber, formatTensorValue} from './mechanical-bc-tensor.js';

const scientific = new Intl.NumberFormat('en-US', {
  notation: 'scientific', minimumFractionDigits: 2, maximumFractionDigits: 2,
});

function printedValue(number) {
  // Avoid displaying a signed nonzero load as a zero, even on a narrow page.
  const absolute = Math.abs(number);
  const scientificScale = absolute > 0 && (absolute < .01 || absolute >= 100000);
  return (scientificScale ? scientific.format(number) : formatTensorValue(number)).replaceAll('-', '−');
}

function draw(sheet, title, caption, symbol, magnitude) {
  const {muted, rule} = FigureExport;
  const y = sheet.heading(title, caption);
  const left = sheet.pad + (sheet.mm === 85 ? 44 : 74);
  const dx = (sheet.right - left) / 3;
  const dy = sheet.mm === 85 ? 33 : 38;
  const top = y + 9;
  const axes = ['x', 'y', 'z'];
  sheet.text(left - 6, y, 'Direction', 7, 'end', {fill: muted});
  for (const [i, axis] of axes.entries()) {
    sheet.text(left + dx * (i + .5), y, axis + ' face', 7, 'middle', {fill: muted});
    sheet.text(left - 6, top + dy * (i + .5) + 2.5, axis, 8, 'end');
  }
  for (const [i, key] of TENSOR_COMPONENTS.entries()) {
    const number = magnitude[key];
    const valid = isTensorNumber(number);
    const value = valid ? printedValue(number) : (Object.hasOwn(magnitude, key) ? 'Invalid' : 'Missing');
    const x = left + dx * (i % 3);
    const y = top + dy * Math.floor(i / 3);
    sheet.rect(x, y, dx, dy, !valid ? '#f0f3f5' : '#fff', {stroke: rule, 'stroke-width': .45});
    const label = sheet.text(x + dx / 2, y + dy / 2 - 3.5, symbol, 9.5, 'middle',
      {'font-family':'Times New Roman, serif', 'font-style':'italic', fill:muted});
    const sub = document.createElementNS(label.namespaceURI, 'tspan');
    sub.setAttribute('font-size', '6.5');
    sub.setAttribute('dy', '2.5');
    sub.textContent = key;
    label.append(sub);
    sheet.text(x + dx / 2, y + dy / 2 + 9, value, valid ? 8 : 7, 'middle',
      {fill:valid ? FigureExport.ink : muted, 'font-weight': valid ? 600 : 400});
  }
  const bottom = top + dy * 3;
  const note = 'Rows give the component direction. Columns give the face normal. Reciprocal components are shown independently.';
  sheet.setCaption(title + '.', caption + '.', note, 'Values are rounded to two decimal places. Missing positions have no supplied value.');
  sheet.finish(sheet.includeNote ? sheet.paragraph(bottom + 13, note) - 6 : bottom);
}

// An oblique view keeps all eight corners distinct. Back edges meet at V010.
// Only a target validated by the same layout rules as the viewer is drawn.
function targetGlyph(sheet, item, cx, cy) {
  const {muted} = FigureExport;
  if (!item.projection_supported) {
    sheet.text(cx, cy + 2, 'Unmapped', 6.3, 'middle', {fill: muted});
    return;
  }
  const corner = v => [cx - 13.5 + 17 * v[1] + 10 * v[2], cy + 10 + 5 * v[1] - 9 * v[2] - 16 * v[3]];
  const selected = new Set(item.vertices.map(v => v.toUpperCase()));
  const color = '#095987';
  if (item.target_type === 'Face') {
    const points = [...selected].map(corner);
    const mid = i => points.reduce((sum, p) => sum + p[i], 0) / points.length;
    const x = mid(0), y = mid(1);
    const angle = p => Math.atan2(p[1] - y, p[0] - x);
    points.sort((a, b) => angle(a) - angle(b));
    sheet.add('polygon', {points:points.map(p => p.join(',')).join(' '), fill:'#c2dfe9'});
  }
  for (let i = 0; i < 8; i++) {
    const name = n => 'V' + n.toString(2).padStart(3, '0');
    for (const mask of [1, 2, 4]) {
      if (i & mask) continue;
      const a = name(i), b = name(i | mask);
      const marked = selected.has(a) && selected.has(b);
      const hidden = a === 'V010' || b === 'V010';
      sheet.line(...corner(a), ...corner(b), marked ? color : '#798999', marked ? 1.5 : .55,
        hidden ? {'stroke-dasharray':'2 1.5'} : {});
    }
  }
  if (selected.size === 1) {
    const [x, y] = corner([...selected][0]);
    sheet.add('circle', {cx:x, cy:y, r:2.6, fill:color, stroke:'#fff', 'stroke-width':.5});
  }
}

function axisText(axis) {
  if (axis.status === 'loaded') {
    if (isTensorNumber(axis.magnitude)) return printedValue(axis.magnitude);
    return axis.magnitude == null ? 'Loaded' : 'See JSON';
  }
  return axis.status === 'free' ? 'Free' : axis.status === 'fixed' ? 'Fixed' : 'Unknown';
}

function loadNotes(axes) {
  const loaded = axes.filter(axis => axis.status === 'loaded');
  const notes = loaded.map(axis => axis.load_details.filter(field => field.key !== 'magnitude')
    .map(field => {
      const printed = field.key !== 'step' && isTensorNumber(field.value) ? printedValue(field.value) : field.display;
      return field.key + ' ' + printed;
    }).join(' · '));
  if (new Set(notes).size === 1) return notes[0];
  return notes.map((note, i) => note && loaded[i].direction.toLowerCase() + ' (' + note + ')').filter(Boolean).join(' · ');
}

function drawConditions(sheet, title, caption, items) {
  const {muted, rule, ink, wrap} = FigureExport;
  const left = sheet.pad + 43;
  const col = sheet.mm === 85 ? 36 : 74;
  const split = sheet.right - 3 * col;
  const axisX = i => split + (i + .5) * col;
  let y = sheet.heading(title, caption);
  sheet.text(left, y, 'Location and load', 7, 'start', {fill: muted});
  for (const [i, axis] of ['x', 'y', 'z'].entries()) {
    sheet.text(axisX(i), y, axis, 8, 'middle', {'font-style':'italic'});
  }
  y += 6;
  for (const item of items) {
    const location = item.projection_supported && item.target_type === 'Whole cube' ? 'Whole cube'
      : item.vertices.join('  ');
    const quantity = [item.quantity_label, typeof item.loading_mode === 'string' && item.loading_mode]
      .filter(Boolean).join(' · ');
    const bounded = (text, width, size) => {
      const lines = text.length > 512 ? null : wrap(text, width, size, 4);
      return lines && lines.length <= 4 ? lines : ['See original JSON'];
    };
    const names = item.projection_supported && item.target_type === 'Face' && sheet.mm === 85
      ? [item.vertices.slice(0, 2).join(' '), item.vertices.slice(2).join(' ')]
      : bounded(location, split - left - 3, 7);
    const labels = bounded(quantity, split - left - 3, 6.7);
    const notes = bounded(loadNotes(item.axes), sheet.right - left - 3, 6.5);
    const lines = [...names, ...labels, ...notes];
    const height = Math.max(43, lines.length * 9 + 12);
    const cy = y + height / 2;
    sheet.line(sheet.pad, y, sheet.right, y, rule, .55);
    targetGlyph(sheet, item, sheet.pad + 19, cy);
    lines.forEach((text, i) => {
      const name = i < names.length;
      sheet.text(left, cy + 2.4 + (i - (lines.length - 1) / 2) * 9, text,
        name ? 7 : 6.5, 'start', {fill:name ? ink : muted});
    });
    item.axes.forEach((axis, i) => {
      const value = axisText(axis);
      const numeric = axis.status === 'loaded' && isTensorNumber(axis.magnitude);
      const size = FigureExport.length(value, 7.3, numeric) > col - 2 ? 6.1 : 7.3;
      sheet.text(axisX(i), cy + 2.5 - notes.length * 4.5, value, size, 'middle',
        {fill:numeric ? '#095987' : ink, 'font-weight':numeric ? 700 : 400});
    });
    y += height;
  }
  sheet.line(sheet.pad, y, sheet.right, y, rule, .55);
  y += 12;
  const note = 'Load signs indicate direction. Dashed lines mark back edges. Vertex digits follow x, y and z.';
  sheet.setCaption(title + '.', caption + '.', 'Each row represents one condition in the supplied order.', note,
    items.some(item => !item.projection_supported) && 'Locations with unrecognized vertex sets are left unmapped.');
  if (sheet.includeNote) y = sheet.paragraph(y, note);
  sheet.finish(y - 6);
}

function installConditions(privateData) {
  const items = mechanicalBcItems.filter(item => item.is_defined && !item.is_tensor_load);
  if (!items.length) return;
  const header = document.querySelector('.bc-panel-title');
  const pageSize = 6;
  const pages = document.createElement('select');
  pages.setAttribute('aria-label', 'Boundary conditions to export');
  pages.dataset.bcPage = '';
  pages.className = 'form-select form-select-sm w-auto ms-auto';
  if (items.length > pageSize) {
    for (let start = 0; start < items.length; start += pageSize) {
      pages.add(new Option(`Rows ${start + 1} to ${Math.min(start + pageSize, items.length)}`, start));
    }
    header.append(pages);
  }
  const title = 'Boundary conditions';
  const button = FigureExport.button('boundary', 'boundary conditions by axis', () => {
    const start = Number(pages.value);
    const rows = items.slice(start, start + pageSize);
    const caption = items.length > pageSize ? `XYZ conditions ${start + 1} to ${start + rows.length} of ${items.length}`
      : `${items.length} recorded XYZ condition${items.length === 1 ? '' : 's'}`;
    FigureExport.open({
      title, private:privateData, name:'boundary-conditions-' + (start + 1),
      scope:privateData ? 'Private object. Check permission before sharing the figure.' : 'Public object.',
      note:'Only supplied XYZ conditions are shown, in record order. Tensor matrices are exported separately. Use the original JSON for full precision.',
      draw:sheet => drawConditions(sheet, title, caption, rows),
    });
  });
  button.textContent = 'Export XYZ';
  if (items.length > pageSize) button.classList.add('ms-0');
  header.append(button);
}

function install() {
  const panel = document.querySelector('[data-bc-tensor-panel]');
  if (!panel || !window.FigureExport) return;
  const conditions = mechanicalBcItems.filter(item => item.is_tensor_load);
  const privateData = panel.dataset.access !== 'all';
  installConditions(privateData);
  if (!conditions.length) return;
  const condition = panel.querySelector('[data-tensor-condition]');
  const record = panel.querySelector('[data-tensor-load]');

  function figure(index, position) {
    const item = conditions[index];
    const load = item?.tensor_loads[position];
    if (!load || !TENSOR_COMPONENTS.some(key => isTensorNumber(load.magnitude?.[key]))) return null;
    const strain = item.loading_type === 'strain';
    const title = strain ? 'Applied strain tensor' : 'Applied stress tensor';
    const raw = plotUnits?.[strain ? 'Strain' : 'Stress'];
    const unit = strain && (raw === 1 || raw === '1') ? 'Dimensionless'
      : typeof raw === 'string' ? raw.trim() : '';
    const step = load.details.find(detail => detail.key === 'step');
    const location = item.projection_supported ? 'Whole cube' : 'Unmapped vertices';
    const caption = [conditions.length === 1 ? location : `${location} ${index + 1} of ${conditions.length}`,
      item.tensor_loads.length > 1 && `Record ${position + 1} of ${item.tensor_loads.length}`,
      step?.display && 'Step ' + step.display, unit || 'Unit not supplied',
      typeof item.loading_mode === 'string' && item.loading_mode].filter(Boolean).join(' · ');
    return {
      title, private:privateData,
      name:`${strain ? 'strain' : 'stress'}-tensor-${index + 1}-record-${position + 1}`,
      scope: privateData ? 'Private object. Check permission before sharing the figure.' : 'Public object.',
      note: 'Shows all nine positions in the current record, independent of the animation selection. Values are rounded for print. Download the original JSON for full precision.',
      draw: sheet => draw(sheet, title, caption, strain ? 'ε' : 'σ', load.magnitude),
    };
  }

  if (!panel.hidden) {
    const current = () => figure(condition.selectedIndex, record.selectedIndex);
    const button = FigureExport.button('tensor', 'applied tensor', () => {
      const view = current();
      if (view) FigureExport.open(view);
    });
    button.textContent = 'Export matrix';
    const refresh = () => { button.hidden = !current(); };
    panel.querySelector('.bc-tensor-filters').prepend(button);
    panel.addEventListener('change', refresh);
    refresh();
  } else {
    // WebGL may be unavailable. Retain the native per-record details and numeric figure.
    document.querySelectorAll('[data-bc-tensor-fallback] .bc-tensor-loads').forEach((group, i) => {
      group.querySelectorAll('details').forEach((detail, j) => {
        if (!figure(i, j)) return;
        const button = FigureExport.button('tensor', 'applied tensor', () => FigureExport.open(figure(i, j)));
        button.textContent = 'Export matrix';
        detail.append(button);
      });
    });
  }
}

document.addEventListener('DOMContentLoaded', install);
