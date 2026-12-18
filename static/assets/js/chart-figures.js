/* Export only the counts and intervals used by the current dashboard. */
(function () {
  'use strict';
  const scope = document.querySelector('#chart-figure-scope');
  if (!scope || !window.FigureExport) return;
  const {length, ink, muted, rule, palette, matrix} = FigureExport;
  const [blue, , teal, purple] = palette;
  const total = Number(scope.dataset.total);
  const own = scope.dataset.scope === 'mine';
  const privateScope = scope.dataset.private === 'yes';
  const bold = {'font-weight': 700};
  const titles = {
    phase: 'Material phases', results: 'Stress–strain coverage', models: 'Constitutive models',
    loading: 'Loading types and modes', temperature: 'Temperature distribution',
    grain_count: 'Grains per phase', texture: 'Texture types', software: 'Simulation software',
  };
  const notes = {
    phase: 'Matched objects have a stress component and the same total strain component. This includes calculated equivalents. Counts can overlap across phase names.',
    results: 'Matching includes eligible calculated equivalents. A common component does not guarantee equal sample counts or compatible units.',
    models: 'Elastic and plastic models are counted separately. Each object counts once per model in each family.',
    loading: 'Each object counts once per type and mode reported together in one boundary condition. An object can contribute to several pairs.',
    temperature: 'Only usable temperatures are counted. The CSV preserves the exact temperature bounds in kelvin and shows which intervals include the upper bound.',
    grain_count: 'Each reported phase contributes one observation. Quartiles use linear interpolation. The CSV contains the five summary values.',
    texture: 'Each object counts once per texture type. The print version uses a common baseline to compare counts.',
    software: 'Each object counts once per software name. Abaqus and Abaqus CAE variants are grouped together.',
  };

  function positions(peak) {
    const magnitude = 10 ** Math.floor(Math.log10(peak / 4));
    const step = Math.max(1, [1, 2, 5, 10].find(factor => factor * magnitude >= peak / 4) * magnitude);
    return Array.from({length: Math.ceil(peak / step) + 1}, (_, i) => i * step);
  }

  function tickLabels(sheet, ticks, left, right, y) {
    // Centre every tick unless a long boundary label would leave the page.
    const all = ticks.map(({label, position}) => ({
      label: String(label).replace(/e\+?(-?\d+)$/i, (_, exponent) => '×10' +
        exponent.replace(/[-\d]/g, c => c === '-' ? '⁻' : '⁰¹²³⁴⁵⁶⁷⁸⁹'[Number(c)])),
      x: left + (right - left) * position,
    }));
    let end = -Infinity;
    const final = all[all.length - 1];
    const lastStart = final.x - length(final.label) / (final.x + length(final.label) / 2 > sheet.width - 3 ? 1 : 2);
    for (const [i, tick] of all.entries()) {
      const first = i === 0;
      const last = i === all.length - 1;
      const half = length(tick.label) / 2;
      if (!first && !last && (tick.x - half < end + 4 || tick.x + half > lastStart - 4)) continue;
      const anchor = tick.x - half < 3 ? 'start' : tick.x + half > sheet.width - 3 ? 'end' : 'middle';
      sheet.line(tick.x, y, tick.x, y + 3);
      sheet.text(tick.x, y + 11, tick.label, 7, anchor);
      end = tick.x + half * (first ? 2 : 1);
    }
  }

  function categories(sheet, y, key, spec) {
    const phase = key === 'phase', models = key === 'models', pairs = key === 'loading';
    const rows = spec.rows, names = rows.map(row => pairs ? row.type + ' / ' + row.mode : row.display_label || row.label);
    const values = rows.map(row => phase ? row.matched + ' / ' + row.count : String(row.count));
    const right = sheet.right - Math.max(...values.map(value => length(value, 7, true) + 9), phase ? 49 : 19);
    const maxName = Math.max(26, Math.min(sheet.inner * .39, right - sheet.pad - 86));
    const nameSpace = Math.min(maxName, Math.max(40, ...names.map(name => {
      const size = length(name) + 2;
      return size > maxName * 3 ? 55 : size;
    })));
    const left = sheet.pad + nameSpace + 6;
    const ticks = positions(Math.max(...rows.map(row => row.count)));
    const scale = (right - left) / ticks.at(-1);
    const lines = names.map((name, i) => sheet.label('L' + (i + 1), name, nameSpace, rows.length > 10 ? 1 : 3));
    const headers = pairs ? ['Type', 'Mode'] : models ? ['Family', 'Model'] : [titles[key]];
    sheet.table = [[...headers, 'Print label', 'Objects', ...(phase ? ['Matched objects'] : []), 'Scope objects']];
    if (phase) {
      sheet.rect(sheet.pad, y - 5, 10, 5, teal);
      sheet.text(sheet.pad + 14, y, 'Matched', 6.8);
      sheet.rect(sheet.pad + 51, y - 5, 10, 5, '#acc7dc');
      sheet.text(sheet.pad + 65, y, 'Other', 6.8);
      sheet.text(sheet.right, y, 'Matched / total', 6.8, 'end', bold);
      y += 9;
    }
    const start = y;
    const layout = rows.map((row, i) => {
      const heading = models && row.family !== rows[i - 1]?.family;
      if (heading) y += 12;
      const height = Math.max(rows.length > 10 ? 13 : 19, lines[i].length * 9 + 4);
      const center = y + height / 2;
      y += height;
      return {row, heading, center, top: y - height};
    });
    sheet.line(left, start, left, y);
    layout.forEach(({row, heading, center, top}, i) => {
      const color = models ? row.family === 'Elastic' ? purple : teal : blue;
      if (heading) sheet.text(sheet.pad, top - 4, row.family, 7.3, 'start', bold);
      lines[i].forEach((line, j) => sheet.text(left - 6, center + 2.4 + (j - (lines[i].length - 1) / 2) * 9, line, 7, 'end'));
      const h = rows.length > 10 ? 6 : 8;
      sheet.rect(left, center - h / 2, row.count * scale, h, phase ? '#acc7dc' : color);
      if (phase) sheet.rect(left, center - h / 2, row.matched * scale, h, teal);
      sheet.text(sheet.right, center + 2.4, values[i], 7, 'end', bold);
      const original = pairs ? [row.type, row.mode] : models ? [row.family, row.display_label] : [row.label];
      sheet.table.push([...original, lines[i].join(' '), row.count, ...(phase ? [row.matched] : []), total]);
    });
    sheet.line(left, y, right, y);
    const steps = ticks.map(value => ({position: value / ticks.at(-1), label: String(value)}));
    tickLabels(sheet, steps, left, right, y);
    sheet.text((left + right) / 2, y + 23, 'Objects', 7.5, 'middle');
    return y + 38;
  }

  function coverage(sheet, y, spec) {
    const fraction = spec.rows[0].count / total;
    const r = sheet.mm === 85 ? 32 : 46;
    const cx = sheet.pad + r * 1.2, cy = y + r * 1.2 + 3;
    const stroke = r * .38, other = '#b7cde0';
    sheet.add('circle', {cx, cy, r, fill: 'none', stroke: other, 'stroke-width': stroke});
    if (fraction) sheet.add('circle', {cx, cy, r, fill: 'none', stroke: teal, 'stroke-width': stroke,
      'stroke-dasharray': `${2 * Math.PI * r * fraction} ${2 * Math.PI * r}`, transform: `rotate(-90 ${cx} ${cy})`});
    sheet.text(cx, cy, spec.rows[0].percent_label + '%', 10.5, 'middle', bold);
    sheet.text(cx, cy + 10, 'Matched', 6.8, 'middle', {fill: muted});
    const left = cx + r + 20;
    sheet.table = [['Stress and total strain', 'Objects', 'Scope objects']];
    const x = left + (sheet.right - left) * .68;
    sheet.text(x, cy - 15, 'Objects', 6.8, 'end', {fill: muted});
    sheet.text(sheet.right, cy - 15, 'Share', 6.8, 'end', {fill: muted});
    sheet.line(left, cy - 10, sheet.right, cy - 10, rule);
    spec.rows.forEach((row, i) => {
      const label = i === 0 ? 'Matched' : 'No match';
      const baseline = cy + 2 + i * 16;
      sheet.rect(left, baseline - 5.5, 6, 6, i ? other : teal);
      sheet.text(left + 10, baseline, label, 7.4);
      sheet.text(x, baseline, row.count, 7.4, 'end', bold);
      sheet.text(sheet.right, baseline, row.percent_label + '%', 7.4, 'end');
      sheet.table.push([label, row.count, total]);
    });
    return cy + r + 23;
  }

  function temperature(sheet, y, spec) {
    const {bins} = spec;
    const steps = positions(Math.max(...bins.map(bin => bin.count)));
    const left = sheet.pad + Math.max(...steps.map(value => length(value))) + 7;
    const h = sheet.mm === 85 ? 100 : 143;
    const bottom = y + h + 18;
    const stride = (sheet.right - left) / bins.length;
    sheet.text(left, y, 'Objects', 7.5);
    for (const step of steps) {
      const cy = bottom - h * step / steps.at(-1);
      sheet.line(left - 3, cy, left, cy);
      sheet.text(left - 6, cy + 2.4, step, 7, 'end');
    }
    const ticks = [];
    const showCounts = bins.every(bin => length(bin.count, 6, true) < stride - 2);
    sheet.table = [['Lower bound (K)', 'Upper bound (K)', 'Upper bound included', 'Objects', 'Scope objects']];
    bins.forEach((bin, i) => {
      const height = h * bin.count / steps.at(-1);
      const cx = left + (i + .5) * stride;
      const width = spec.constant ? 48 : stride - .5;
      sheet.rect(cx - width / 2, bottom - height, width, height, blue);
      if (bin.count && showCounts) {
        const size = length(bin.count, 7, true) < stride - 2 ? 7 : 6;
        sheet.text(cx, bottom - height - 4, bin.count, size, 'middle', bold);
      }
      ticks.push({position: spec.constant ? .5 : i / bins.length, label: bin.display_low});
      sheet.table.push([bin.low, bin.high, bin.inclusive, bin.count, total]);
    });
    if (!spec.constant) ticks.push({position: 1, label: bins.at(-1).display_high});
    sheet.line(left, y + 18, left, bottom);
    sheet.line(left, bottom, sheet.right, bottom);
    tickLabels(sheet, ticks, left, sheet.right, bottom);
    sheet.text((left + sheet.right) / 2, bottom + 24, 'Temperature (K)', 7.5, 'middle');
    return bottom + 39;
  }

  function grain(sheet, top, spec) {
    const left = sheet.pad + 5, right = sheet.right - 5;
    const [min, q1, median, q3, max] = spec.positions.map(position => left + position * (right - left));
    const y = top + 20;
    if (spec.constant) {
      sheet.add('circle', {cx: median, cy: y, r: 3.2, fill: blue});
      sheet.line(median, y + 5, median, y + 20, muted, .5, {'stroke-dasharray': '2 2'});
    } else {
      sheet.line(min, y, max, y, ink, .85);
      for (const end of [min, max]) sheet.line(end, y - 6, end, y + 6, ink, .85);
      sheet.rect(q1, y - 12, q3 - q1, 24, '#c6e0ef', {stroke: blue, 'stroke-width': .85});
      sheet.line(median, y - 12, median, y + 12, ink, 1.4);
    }
    sheet.line(left, y + 22, right, y + 22);
    tickLabels(sheet, spec.ticks, left, right, y + 22);
    sheet.text(sheet.width / 2, y + 46, 'Grain count', 7.5, 'middle');
    const names = ['Minimum', 'Q1', 'Median', 'Q3', 'Maximum'];
    sheet.table = [[...names, 'Phases', 'Objects', 'Scope objects'],
      [...spec.values, spec.observations, spec.objects, total]];
    let end = y + 60;
    if (spec.constant) return end;
    if (Number.isFinite(spec.detail_fraction)) {
      const start = sheet.pad + 75;
      const width = sheet.right - start;
      const mark = start + width * spec.detail_fraction;
      sheet.text(sheet.pad, end + 3, 'Enlarged Q1 to Q3', 7, 'start', {fill: muted});
      sheet.rect(start, end - 5, width, 11, '#c6e0ef', {stroke: blue, 'stroke-width': .85});
      sheet.line(mark, end - 5, mark, end + 6, ink, 1.4);
      end += 18;
    }
    if (spec.values.some(value => length(value) > sheet.inner / 5 - 4)) {
      if (q3 - q1 >= 2.5 && !Number.isFinite(spec.detail_fraction)) return end;
      const stats = names.slice(1, 4).map((name, i) => name + ' ' + spec.values[i + 1].replace(/\.0+$/, ''));
      return sheet.paragraph(end, stats.join('  ·  '), 7) + 3;
    }
    sheet.line(sheet.pad, end - 4, sheet.right, end - 4, rule, .45);
    names.forEach((label, i) => {
      const x = sheet.pad + sheet.inner * (i + .5) / 5;
      sheet.text(x, end + 6, label, 6.7, 'middle', {fill: muted});
      sheet.text(x, end + 16, spec.values[i].replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, ''), 7, 'middle', bold);
    });
    return end + 30;
  }

  function draw(sheet, key, spec) {
    const objects = spec.objects ?? total;
    const denominator = total + (total === 1 ? ' object' : ' objects');
    const caption = key === 'grain_count'
      ? `${spec.observations} phase observation${spec.observations === 1 ? '' : 's'} from ${objects} of ${denominator}`
      : key === 'results' ? denominator + ' in scope' : `${objects} of ${denominator} with data`;
    const shown = spec.counts ? spec.counts.flat().filter(Boolean).length : spec.rows?.length;
    const page = spec.start ? `Additional categories ${spec.start}–${spec.end} of ${spec.additional}`
      : shown < spec.categories ? `${shown} of ${spec.categories} ${key === 'loading' ? 'reported pairs' : 'categories'} shown` : '';
    const top = sheet.heading(titles[key], [caption, page].filter(Boolean).join('   ·   '));
    let end;
    if (key === 'results') end = coverage(sheet, top, spec);
    else if (key === 'temperature') end = temperature(sheet, top, spec);
    else if (key === 'grain_count') end = grain(sheet, top, spec);
    else if (spec.counts) end = matrix(sheet, top, {...spec, xName: 'Mode', yName: 'Loading type'});
    else end = categories(sheet, top, key, spec);
    const offset = spec.offset && spec.offset + (key === 'temperature' ? ' K' : '');
    if (offset) end = sheet.paragraph(end, 'Axis offset: ' + offset);
    const footnotes = {
      phase: 'A match requires stress and total strain in the same component, including calculated equivalents. Phase counts can overlap.',
      results: 'Stress and total strain share a component in matched objects. Calculated equivalents are included.',
      loading: 'Objects per reported type and mode pair in the same boundary condition. Counts can overlap.',
      temperature: 'The median is ' + spec.median + ' K.' + (spec.constant ? ' All observations have the same value.'
        : ' Intervals include their lower bound. Only the last includes its upper bound.'),
      grain_count: spec.constant ? 'All observations have a grain count of ' + spec.values?.[0] + '.'
        : 'The box spans the middle 50% and the line marks the median. Whiskers show the full range. Quartiles use linear interpolation.',
      software: 'Abaqus variants are grouped. An object can report several software names.',
    };
    let note = footnotes[key] || 'Each object counts once per category. Category counts can overlap.';
    if (key === 'grain_count' && Number.isFinite(spec.detail_fraction)) {
      note = 'Whiskers span the full range. The enlarged box shows the linearly interpolated quartiles and median on a separate linear scale.';
    }
    const subset = own ? (privateScope ? 'all uploads from one account' : 'public uploads from one account') : 'public data';
    const data = own ? `${denominator} (${subset})` : `${total} public data object${total === 1 ? '' : 's'}`;
    const included = key === 'results' ? `${spec.rows[0].count} of ${denominator} matched.`
      : key === 'grain_count' ? caption + '.' : `Usable data were available for ${objects} of ${denominator}.`;
    sheet.setCaption(titles[key] + '.', 'The dataset comprises ' + data + '.', included,
      page && page + '.', offset && `The horizontal axis uses an offset of ${offset}.`, note);
    if (sheet.includeNote) end = sheet.paragraph(end, note);
    sheet.finish(end - (sheet.includeNote ? 6 : 10));
  }

  const figures = JSON.parse(document.querySelector('#chart-figures').textContent);
  for (const [id, spec] of Object.entries(figures)) {
    const key = id.replace(/^more-/, '');
    const target = spec.start ? document.getElementById(id)
      : document.querySelector(`[data-statistic="${key}"] .charts-panel-heading`);
    if (!target) continue;
    const title = titles[key] + (spec.start ? ' · Additional categories' : '');
    const trigger = FigureExport.button(id, title, () => {
      FigureExport.open({
        title, name: (own ? 'my-' : 'public-') + id.replaceAll('_', '-'),
        scope: privateScope ? 'My uploads, including private data. Check before sharing.'
          : own ? 'My public uploads' : 'Public database',
        private: privateScope, note: notes[key], draw: sheet => draw(sheet, key, spec),
      });
    });
    if (spec.start) target.querySelector('summary').after(trigger);
    else target.append(trigger);
  }
})();
