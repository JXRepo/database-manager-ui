const StudyCurves = (() => {
  'use strict';

  function roundedDecimal(value, places = 2) {
    const [coefficient, exponentText = '0'] = Math.abs(value).toString().toLowerCase().split('e');
    const [integer, fraction = ''] = coefficient.split('.');
    const digits = BigInt(integer + fraction);
    const shift = Number(exponentText) - fraction.length + places;
    let rounded;
    if (shift >= 0) rounded = digits * 10n ** BigInt(shift);
    else {
      const divisor = 10n ** BigInt(-shift);
      rounded = digits / divisor + (digits % divisor * 2n >= divisor ? 1n : 0n);
    }
    const text = rounded.toString().padStart(places + 1, '0');
    return (value < 0 && rounded !== 0n ? '−' : '') + text.slice(0, -places) + '.' + text.slice(-places);
  }

  function tickText(value) {
    if (value === 0) return '0';
    if (Math.abs(value) >= 10000 || Math.abs(value) < .01) {
      const [mantissa, exponent] = value.toExponential().split('e');
      let rounded = roundedDecimal(Number(mantissa));
      let power = Number(exponent);
      if (rounded === '10.00' || rounded === '−10.00') {
        rounded = rounded[0] === '−' ? '−1.00' : '1.00';
        power += 1;
      }
      return rounded + 'e' + (power < 0 ? '−' + Math.abs(power) : '+' + power);
    }
    return roundedDecimal(value);
  }

  function hasCurve(record) {
    if (record.state !== 'ready' || !Array.isArray(record.x) || !Array.isArray(record.y)
        || !record.x.length || record.x.length !== record.y.length) return false;
    return record.x.every(Number.isFinite) && record.y.every(Number.isFinite);
  }

  function bounds(records) {
    const result = {x: [0, 0], y: [0, 0]};
    for (const record of records) {
      if (!hasCurve(record)) continue;
      for (let index = 0; index < record.x.length; index++) {
        result.x[0] = Math.min(result.x[0], record.x[index]);
        result.x[1] = Math.max(result.x[1], record.x[index]);
        result.y[0] = Math.min(result.y[0], record.y[index]);
        result.y[1] = Math.max(result.y[1], record.y[index]);
      }
    }
    if (result.x[0] === result.x[1]) result.x[1] = 1;
    if (result.y[0] === result.y[1]) result.y[1] = 1;
    return result;
  }

  function position(value, limits, start, end) {
    const magnitude = Math.max(Math.abs(limits[0]), Math.abs(limits[1]));
    const low = limits[0] / magnitude;
    const high = limits[1] / magnitude;
    return start + (value / magnitude - low) / (high - low) * (end - start);
  }

  function projected(record, limits, area) {
    const points = [];
    if (!hasCurve(record)) return points;
    for (let index = 0; index < record.x.length; index++) {
      points.push({x: position(record.x[index], limits.x, area.left, area.right),
        y: position(record.y[index], limits.y, area.bottom, area.top), index});
    }
    return points;
  }

  function singlePosition(points) {
    return points.length > 0 && points.every(point => point.x === points[0].x && point.y === points[0].y);
  }

  // Use one factor per axis. Normalize first to avoid subtracting opposite extreme doubles.
  function scale(limits) {
    const magnitude = Math.max(...limits.map(Math.abs));
    const [digits, power] = magnitude.toExponential().split('e');
    const scientific = magnitude < .1 || magnitude >= 10000;
    const coefficients = scientific ? limits.map(value => value / magnitude * Number(digits)) : limits;
    const desired = (coefficients[1] - coefficients[0]) / 5;
    const base = 10 ** Math.floor(Math.log10(desired));
    const step = base * [1, 2, 2.5, 5, 10].find(factor => factor * base >= desired * (1 - 1e-12));
    const first = Math.ceil(coefficients[0] / step - 1e-12);
    const last = Math.floor(coefficients[1] / step + 1e-12);
    const ticks = [];
    for (let i = first; i <= last; i++) {
      const value = Number((step * i).toPrecision(12));
      const fraction = i === 0 ? position(0, limits, 0, 1) : position(value, coefficients, 0, 1);
      ticks.push({label: String(value).replace('-', '−'), position: Math.max(0, Math.min(1, fraction))});
    }
    const exponent = power.replace('+', '').replace(/[-\d]/g, c => c === '-' ? '⁻' : '⁰¹²³⁴⁵⁶⁷⁸⁹'[Number(c)]);
    return {ticks, factor: scientific ? '×10' + exponent : ''};
  }

  function unitLabel(record, axis) {
    const unit = record[axis + '_unit'];
    if (axis === 'x' && unit === '1') return '−';
    return unit || 'Not supplied';
  }

  const palette = ['#155f97', '#b44b12', '#08745b', '#774891'];
  const patterns = [[], [6, 2.5], [1, 2.2], [6, 2.2, 1, 2.2]];

  function overlaps(records) {
    const groups = [];
    records.forEach((record, i) => {
      const match = groups.find(([j]) => record.x.length === records[j].x.length &&
        record.x.every((x, k) => x === records[j].x[k] && record.y[k] === records[j].y[k]));
      if (match) match.push(i);
      else groups.push([i]);
    });
    return groups.filter(group => group.length > 1);
  }

  function nearestSample(series, x, y, tolerance = 12) {
    let nearest = null;
    let best = tolerance * tolerance;
    for (const item of series) {
      const points = item.points;
      for (let index = 0; index < points.length; index++) {
        const first = points[index];
        const second = points[index + 1] || first;
        const dx = second.x - first.x, dy = second.y - first.y;
        const span = dx * dx + dy * dy;
        const fraction = span ? Math.max(0, Math.min(1, ((x - first.x) * dx + (y - first.y) * dy) / span)) : 0;
        const distance = (x - first.x - dx * fraction) ** 2 + (y - first.y - dy * fraction) ** 2;
        if (distance > best || (nearest && distance === best)) continue;
        const recorded = (x - first.x) ** 2 + (y - first.y) ** 2 <= (x - second.x) ** 2 + (y - second.y) ** 2 ? first : second;
        best = distance;
        nearest = {record: item.record, index: recorded.index, point: recorded};
      }
    }
    return nearest;
  }

  function canOverlay(payload) {
    return payload.overlay_allowed === true && Array.isArray(payload.records)
      && payload.records.length >= 2 && payload.records.every(hasCurve);
  }

  return {tickText, hasCurve, bounds, position, projected, nearestSample, canOverlay,
    singlePosition, scale, unitLabel, palette, patterns, overlaps};
})();

if (typeof module !== 'undefined' && module.exports) module.exports = StudyCurves;
else if (typeof window !== 'undefined') window.StudyCurves = StudyCurves;

if (typeof document !== 'undefined') (() => {
  'use strict';

  const section = document.getElementById('study-curves');
  if (!section) return;
  const workspace = document.getElementById('study-workspace');
  const form = document.getElementById('study-curves-form');
  const status = document.getElementById('study-curves-status');
  const retry = document.getElementById('study-curves-retry');
  const toolbar = document.getElementById('study-curves-toolbar');
  const separate = document.getElementById('study-curves-separate');
  const overlay = document.getElementById('study-curves-overlay');
  const overlayNote = document.getElementById('study-curves-overlay-note');
  const scaleNote = document.getElementById('study-curves-scale-note');
  const separateView = document.getElementById('study-curves-records');
  const overlayView = document.getElementById('study-curves-overlay-view');
  const clearFocus = document.getElementById('study-curves-clear-focus');
  const {palette, patterns} = StudyCurves;
  const sourceLinks = new Map(Array.from(section.querySelectorAll('[data-curve-source]'), link => [Number(link.dataset.curveSource), link]));
  let payload = null;
  let loading = false;
  let controller = null;
  let active = null;
  const plots = [];
  const colors = new Map();
  let presentation = section.dataset.view || 'separate';
  const exportButton = window.FigureExport && window.StudyFigures
    ? FigureExport.button('study-curves', 'comparison curves', () => {
      if (payload && !pendingChanges()) StudyFigures.exportCurves(payload, presentation === 'overlay');
    }) : null;
  if (exportButton) toolbar.append(exportButton);

  function pendingChanges() {
    return payload && (form.elements.curve_component.value !== payload.component
      || form.elements.curve_strain.value !== payload.strain);
  }

  function checkSelection() {
    if (!payload) return;
    const changed = pendingChanges();
    const ready = payload.records.some(StudyCurves.hasCurve);
    if (exportButton) {
      exportButton.hidden = !ready;
      exportButton.disabled = changed;
    }
    status.textContent = changed ? 'Choose Update curves to apply the new selection.'
      : ready ? '' : 'No complete paired curves are available for the selected component and strain.';
  }

  function preservePresentation() {
    window.dispatchEvent(new CustomEvent('study:state-change', {detail: {
      curve_open: section.open ? '1' : '0',
      curve_view: presentation === 'overlay' ? 'overlay' : null,
      curve_component: payload?.component || form.elements.curve_component.value,
      curve_strain: payload?.strain || form.elements.curve_strain.value,
    }}));
  }

  function showPresentation(next, remember = true) {
    presentation = next === 'overlay' && payload && StudyCurves.canOverlay(payload) ? 'overlay' : 'separate';
    const combined = presentation === 'overlay';
    separateView.hidden = combined; overlayView.hidden = !combined;
    scaleNote.textContent = combined ? 'All curves use the same axes and scale.' : 'Each panel uses its own scale.';
    separate.setAttribute('aria-pressed', String(!combined)); overlay.setAttribute('aria-pressed', String(combined));
    for (const plot of plots) plot.resize();
    if (remember) preservePresentation();
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function selectRecord(pk) {
    active = pk;
    clearFocus.hidden = active === null;
    for (const node of workspace.querySelectorAll('[data-study-object]')) {
      const selected = Number(node.dataset.studyObject) === pk;
      node.classList.toggle('is-study-active', selected);
      if (selected) node.style.setProperty('--study-focus-color', colors.get(pk));
      else node.style.removeProperty('--study-focus-color');
    }
    for (const node of section.querySelectorAll('[data-curve-record]')) {
      const selected = Number(node.dataset.curveRecord) === pk;
      node.classList.toggle('is-study-active', selected);
      node.querySelector('button')?.setAttribute('aria-pressed', String(selected));
    }
    for (const button of section.querySelectorAll('[data-curve-highlight]')) {
      button.setAttribute('aria-pressed', String(Number(button.dataset.curveHighlight) === pk));
    }
    for (const plot of plots) plot.draw();
    section.dataset.activeRecord = active === null ? '' : String(active);
  }

  function seriesLabel(record) {
    return `${record.y_label || 'Stress'} (${record.y_unit}) / ${record.x_label || 'Strain'} (${record.x_unit})`;
  }

  function buildPlot(parent, records, name) {
    const holder = element('div', 'study-curve-plot');
    const canvas = element('canvas');
    canvas.tabIndex = 0;
    canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', name + '. Complete paired curve in recorded order. Use arrow keys to inspect samples.');
    canvas.textContent = 'The recorded response curve is available on the source record.';
    const hover = element('p', 'study-curve-hover');
    hover.setAttribute('role', 'status');
    holder.append(canvas);
    parent.append(holder, hover);
    const context = canvas.getContext('2d');
    if (!context) throw new Error('Canvas unavailable');
    const limits = StudyCurves.bounds(records);
    const marker = element('span', 'study-sample-marker');
    marker.hidden = true;
    holder.append(marker);
    const xAxis = StudyCurves.scale(limits.x);
    const yAxis = StudyCurves.scale(limits.y);
    const keyboardIndices = new Map();
    let series = [];
    let area;
    let width = 0, height = 0;
    let pending = 0;

    function showSample(sample) {
      if (pending) cancelAnimationFrame(pending);
      pending = 0;
      const pk = sample ? String(sample.record.pk) : '';
      const index = sample ? String(sample.index) : '';
      if (canvas.dataset.sampleIndex === index && canvas.dataset.sampleRecord === pk) return;
      hover.textContent = sample ? `${sample.record.title} · Sample ${sample.index} · X: ${sample.record.x[sample.index]} ${sample.record.x_unit} · Y: ${sample.record.y[sample.index]} ${sample.record.y_unit}` : '';
      canvas.dataset.sampleIndex = index;
      canvas.dataset.sampleRecord = pk;
      marker.hidden = !sample;
      if (sample) {
        marker.style.left = sample.point.x + 'px';
        marker.style.top = sample.point.y + 'px';
        marker.style.background = colors.get(sample.record.pk);
        keyboardIndices.set(sample.record.pk, sample.index);
      }
    }

    function line(x1, y1, x2, y2, color = '#26374b') {
      context.beginPath();
      context.strokeStyle = color;
      context.moveTo(x1, y1);
      context.lineTo(x2, y2);
      context.stroke();
    }

    function axisTitle(symbol, subscript, superscript, unit, x, y, space) {
      context.save();
      context.font = 'italic 17px Georgia, serif';
      const symbolWidth = context.measureText(symbol).width;
      context.font = '12px Georgia, serif';
      const scriptWidth = Math.max(context.measureText(subscript).width, context.measureText(superscript).width);
      context.font = '13px Arial, sans-serif';
      const label = ' (' + unit + ')';
      const unitWidth = context.measureText(label).width;
      const showUnit = unitWidth + symbolWidth + scriptWidth < space;
      const left = x - (symbolWidth + scriptWidth + 1 + (showUnit ? unitWidth : 0)) / 2;
      context.textAlign = 'left'; context.textBaseline = 'alphabetic';
      if (showUnit) context.fillText(label, left + symbolWidth + scriptWidth + 1, y);
      context.font = 'italic 17px Georgia, serif';
      context.fillText(symbol, left, y);
      context.font = '12px Georgia, serif';
      context.fillText(subscript, left + symbolWidth + 1, y + 4);
      if (superscript) context.fillText(superscript, left + symbolWidth + 1, y - 7);
      context.restore();
    }

    function draw() {
      if (!area || !canvas.isConnected || canvas.offsetWidth === 0) return;
      context.clearRect(0, 0, width, height);
      context.save();
      context.font = '12px Arial, sans-serif';
      context.fillStyle = '#192c43';
      context.lineWidth = 1;
      const {left, right, top, bottom} = area;
      context.textAlign = 'center';
      context.textBaseline = 'alphabetic';
      for (const tick of xAxis.ticks) {
        const at = left + tick.position * (right - left);
        if (tick.position > 0 && tick.label === '0') line(at, top, at, bottom, '#bac8d5');
        line(at, bottom, at, bottom + 4);
        context.fillText(tick.label, at, bottom + 18);
      }
      context.textAlign = 'right';
      context.textBaseline = 'middle';
      for (const tick of yAxis.ticks) {
        const at = bottom - tick.position * (bottom - top);
        if (tick.position > 0 && tick.label === '0') line(left, at, right, at, '#bac8d5');
        line(left - 4, at, left, at);
        context.fillText(tick.label, left - 8, at);
      }
      line(left, top, left, bottom);
      line(left, bottom, right, bottom);
      if (xAxis.factor) context.fillText(xAxis.factor, right, bottom + 35);
      context.textAlign = 'left';
      if (yAxis.factor) context.fillText(yAxis.factor, left, top - 13);
      const subscript = payload.component === 'equivalent' ? 'eq' : payload.component;
      axisTitle('ε', subscript, payload.strain === 'plastic' ? 'p' : '', StudyCurves.unitLabel(records[0], 'x'),
        (left + right) / 2, height - 11, right - left - 2 * context.measureText(xAxis.factor).width);
      context.save(); context.translate(15, (top + bottom) / 2); context.rotate(-Math.PI / 2);
      axisTitle('σ', subscript, '', StudyCurves.unitLabel(records[0], 'y'), 0, 0, bottom - top);
      context.restore();
      context.lineCap = context.lineJoin = 'round';
      // A focused line remains visible even when two records trace exactly the same path.
      for (const item of [...series].sort((a,b) => Number(a.record.pk === active) - Number(b.record.pk === active))) {
        context.strokeStyle = colors.get(item.record.pk);
        context.fillStyle = colors.get(item.record.pk);
        context.globalAlpha = active === null || item.record.pk === active || records.length === 1 ? 1 : .35;
        context.lineWidth = item.record.pk === active ? 2.8 : 2;
        context.setLineDash(records.length > 1 ? patterns[item.index].map(value => value * 1.8) : []);
        if (item.single) {
          context.beginPath(); context.arc(item.points[0].x, item.points[0].y, 3, 0, 2 * Math.PI); context.fill();
        } else context.stroke(item.path);
      }
      context.restore();
    }

    function resize() {
      const box = holder.getBoundingClientRect();
      if (!box.width || !box.height) return;
      width = box.width; height = box.height;
      const density = Math.min(window.devicePixelRatio || 1, 3);
      if (area && canvas.width === Math.round(width * density) && canvas.height === Math.round(height * density)) return;
      canvas.width = Math.round(width * density); canvas.height = Math.round(height * density);
      context.setTransform(density, 0, 0, density, 0, 0);
      context.font = '12px Arial, sans-serif';
      const widest = Math.max(...yAxis.ticks.map(tick => context.measureText(tick.label).width));
      area = {left: Math.max(50, widest + 35), right: width - 25, top: yAxis.factor ? 27 : 15, bottom: height - 52};
      showSample(null);
      // Reproject only after a resize. Hover moves a marker, without rebuilding every sample.
      series = records.map(record => {
        const points = StudyCurves.projected(record, limits, area);
        const path = new Path2D();
        points.forEach((point, index) => index ? path.lineTo(point.x, point.y) : path.moveTo(point.x, point.y));
        return {record, points, path, index: payload.records.indexOf(record), single: StudyCurves.singlePosition(points)};
      });
      draw();
    }

    function hit(event) {
      const box = canvas.getBoundingClientRect();
      const priority = [...series].sort((first, second) => Number(second.record.pk === active) - Number(first.record.pk === active));
      return StudyCurves.nearestSample(priority, event.clientX - box.left, event.clientY - box.top);
    }

    canvas.addEventListener('pointermove', event => {
      if (pending) cancelAnimationFrame(pending);
      pending = requestAnimationFrame(() => showSample(hit(event)));
    });
    canvas.addEventListener('pointerleave', () => showSample(null));
    canvas.addEventListener('blur', () => showSample(null));
    canvas.addEventListener('click', event => { const sample = hit(event); if (sample) selectRecord(sample.record.pk); });
    canvas.addEventListener('keydown', event => {
      if (event.key === 'Escape') { showSample(null); return; }
      const item = series.find(item => item.record.pk === active) || series[0];
      if (!item) return;
      if (['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) {
        event.preventDefault();
        let keyboardIndex = keyboardIndices.get(item.record.pk) || 0;
        if (event.key === 'Home') keyboardIndex = 0;
        else if (event.key === 'End') keyboardIndex = item.points.length - 1;
        else keyboardIndex = Math.max(0, Math.min(item.points.length - 1, keyboardIndex + (event.key === 'ArrowRight' ? 1 : -1)));
        showSample({record: item.record, index: keyboardIndex, point: item.points[keyboardIndex]});
      } else if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault(); selectRecord(item.record.pk);
      }
    });
    const observer = 'ResizeObserver' in window ? new ResizeObserver(resize) : null;
    if (observer) observer.observe(holder);
    else window.addEventListener('resize', resize);
    plots.push({draw, resize, dispose() {
      observer?.disconnect();
      window.removeEventListener('resize', resize);
      if (pending) cancelAnimationFrame(pending);
    }});
    resize();
  }

  function discardPlots() {
    for (const plot of plots) plot.dispose();
    separateView.replaceChildren(); overlayView.replaceChildren(); plots.length = 0;
    for (const node of [toolbar, separateView, overlayView, scaleNote, overlayNote,
      document.getElementById('study-curves-guidance')]) node.hidden = true;
    colors.clear();
    payload = null;
  }

  function render() {
    payload.records.forEach((record, index) => colors.set(record.pk, palette[index]));
    for (const record of payload.records) {
      const card = element('article', 'study-curve-record');
      card.dataset.curveRecord = record.pk;
      card.style.setProperty('--curve-color', colors.get(record.pk));
      const heading = element('div', 'study-curve-record-heading');
      const title = element('button', 'study-curve-record-name', record.title);
      title.type = 'button'; title.setAttribute('aria-pressed', 'false');
      title.addEventListener('click', () => selectRecord(record.pk));
      heading.append(title);
      const source = sourceLinks.get(record.pk)?.href;
      if (source) { const link = element('a', '', 'Source'); link.href = source; heading.append(link); }
      card.append(heading, element('p', 'study-curve-record-units', seriesLabel(record)));
      if (StudyCurves.hasCurve(record)) {
        const origin = [record.calculated_y ? 'Calculated equivalent stress' : 'Supplied stress',
          record.calculated_x ? 'calculated equivalent strain' : 'supplied strain'].join('; ');
        card.append(element('p', 'study-curve-record-source', origin));
        if (record.x_count !== record.y_count) {
          card.append(element('p', 'study-curve-record-note', `${record.paired_count} paired samples plotted. The source has ${record.x_count} strain and ${record.y_count} stress values; unmatched tails are not plotted.`));
        }
        buildPlot(card, [record], record.title);
      } else card.append(element('p', 'study-curve-record-note', record.error || 'No complete curve is available for this selection. Open the source record to inspect its data.'));
      separateView.append(card);
    }
    separateView.hidden = false;
    toolbar.hidden = false;
    scaleNote.hidden = false;
    overlay.disabled = !StudyCurves.canOverlay(payload);
    overlay.title = overlay.disabled ? payload.overlay_reason || 'These records cannot share axes.' : 'Show the selected curves on shared axes';
    overlayNote.textContent = overlay.disabled ? payload.overlay_reason : 'Overlay uses the same recorded quantity, component and units. It does not establish scientific comparability.';
    overlayNote.hidden = false;
    if (!overlay.disabled) {
      const legend = element('div', 'study-curve-legend');
      for (const [index, record] of payload.records.entries()) {
        const button = element('button', '', String.fromCharCode(65 + index) + ' · ' + record.title);
        button.type = 'button'; button.dataset.curveHighlight = record.pk;
        button.style.setProperty('--curve-color', colors.get(record.pk));
        const key = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        key.setAttribute('viewBox', '0 0 34 8');
        key.setAttribute('aria-hidden', 'true');
        const dash = document.createElementNS(key.namespaceURI, 'path');
        dash.setAttribute('d', 'M1 4 H33');
        dash.setAttribute('stroke-dasharray', patterns[index].map(value => value * 1.8).join(' ') || 'none');
        key.append(dash);
        button.prepend(key);
        button.setAttribute('aria-pressed', 'false');
        button.addEventListener('click', () => selectRecord(record.pk));
        legend.append(button);
      }
      overlayView.append(legend, element('p', 'study-curve-record-units', seriesLabel(payload.records[0])));
      for (const group of StudyCurves.overlaps(payload.records)) {
        const names = group.map(index => String.fromCharCode(65 + index)).join(', ');
        overlayView.append(element('p', 'study-curve-record-note',
          names + ' overlap at every paired sample. Select a record above to bring its curve forward.'));
      }
      buildPlot(overlayView, payload.records, 'Overlay of selected records');
    }
    document.getElementById('study-curves-guidance').hidden = !payload.records.some(StudyCurves.hasCurve);
    checkSelection();
    section.dataset.loaded = 'true';
    const requested = presentation;
    showPresentation(requested, false);
    if (requested !== presentation) preservePresentation();
    for (const plot of plots) plot.resize();
  }

  async function load() {
    if (loading || payload) return;
    loading = true; retry.hidden = true; status.dataset.error = 'false';
    status.textContent = 'Loading the selected curves…';
    controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 30000);
    try {
      const url = new URL(section.dataset.endpoint, location.href);
      url.searchParams.set('compare', section.dataset.selection);
      url.searchParams.set('curve_component', form.elements.curve_component.value);
      url.searchParams.set('curve_strain', form.elements.curve_strain.value);
      const response = await fetch(url, {headers: {Accept: 'application/json'}, credentials: 'same-origin', cache: 'no-store', signal: controller.signal});
      if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('Could not load curves. Check that you are signed in, then retry.');
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || 'Could not load the selected curves. Retry or open the source records.');
      const expected = section.dataset.selection.split(',').map(Number);
      if (!Array.isArray(result.records) || result.records.length !== expected.length
          || result.records.some((record, index) => record.pk !== expected[index])) throw new Error('The returned selection changed. Reload this comparison before retrying.');
      payload = result;
      render();
    } catch (error) {
      status.dataset.error = 'true';
      if (payload) {
        discardPlots();
        status.textContent = 'Could not draw the curves. Retry or open the source records below.';
      } else {
        status.textContent = error.name === 'AbortError' ? 'Loading timed out. Retry or open the source records.' : error.message;
      }
      retry.hidden = false;
      section.dataset.loaded = 'error';
    } finally { clearTimeout(timeout); loading = false; controller = null; }
  }

  section.addEventListener('toggle', () => {
    preservePresentation();
    if (section.open) load();
  });
  retry.addEventListener('click', load);
  form.addEventListener('change', checkSelection);
  clearFocus.addEventListener('click', () => selectRecord(null));
  separate.addEventListener('click', () => showPresentation('separate'));
  overlay.addEventListener('click', () => {
    if (!payload || !StudyCurves.canOverlay(payload)) return;
    showPresentation('overlay');
  });
  window.addEventListener('pagehide', () => controller?.abort());
  if (section.open) load();
})();
