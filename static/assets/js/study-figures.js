/* Publication views of a loaded Study. No additional record requests. */
(function () {
  'use strict';
  if (!window.FigureExport) return;
  const {matrix, muted, length, wrap} = FigureExport;
  const map = document.querySelector('#study-map-figure');

  function exportMap() {
    const data = JSON.parse(map.textContent);
    const shown = data.counts.flat().reduce((a, b) => a + b, 0);
    const pages = 'Horizontal page ' + data.xPage.join('/') + ' · Vertical page ' + data.yPage.join('/');
    FigureExport.open({
      title: 'Parameter map', name: 'study-parameter-map', width: data.x.length > 5 ? 180 : 85,
      scope: `${shown} objects on this page. Check for private data before sharing.`,
      note: 'The current axis pages are exported together, including zero counts. The CSV keeps the exact coordinates. A selected cell does not filter the image.',
      draw(sheet) {
        const top = sheet.heading('Parameter map', `${shown} shown · ${data.mapped} in this unit · ${data.total} accessible objects`);
        sheet.setCaption(`Parameter map of ${data.yName} against ${data.xName}.`,
          `The cells count ${shown} of ${data.total} accessible objects on the displayed pages.`,
          `${data.mapped} objects were mapped in the selected unit, ${data.other} used other units and ${data.excluded} were excluded.`,
          'Axis positions represent ordered categories.', (data.xPage[1] > 1 || data.yPage[1] > 1) && pages + '.');
        let y = top;
        if (data.xPage[1] > 1 || data.yPage[1] > 1) y = sheet.paragraph(y, pages) + 3;
        y = matrix(sheet, y, {...data, numericAxes: true});
        y = sheet.paragraph(y, `Other temperature units: ${data.other}    ·    Excluded: ${data.excluded}`);
        if (sheet.includeNote) {
          y = sheet.paragraph(y, 'Cells count objects at each recorded pair of values. Spacing represents ordered categories. Temperature units are kept separate.');
        }
        sheet.finish(y - 6);
      },
    });
  }

  if (map) document.querySelector('#study-map-swap').before(FigureExport.button('study-map', 'parameter map', exportMap));

  function style(index, overlay) {
    return {stroke: StudyCurves.palette[index], 'stroke-width': 1.15,
      'stroke-linecap': 'round', 'stroke-linejoin': 'round',
      'stroke-dasharray': overlay && index ? StudyCurves.patterns[index].join(' ') : 'none'};
  }

  function legend(sheet, item, left, y, width, overlay, common = false) {
    const {index, record, ready} = item;
    const label = sheet.label(String.fromCharCode(65 + index), record.title,
      common ? Math.min(width - 30, sheet.inner * .39) : width * .39, 1, 8, true)[0];
    const attributes = style(index, overlay);
    if (ready) sheet.line(left + 1, y - 2.5, left + 22, y - 2.5, attributes.stroke, 1.15, attributes);
    sheet.text(left + (ready ? 27 : 0), y, label, 8, 'start', {'font-weight': 700});
    if (common) return y + 13;
    if (!ready) {
      sheet.text(left + width, y, 'Curve unavailable', 7, 'end', {fill: muted});
      return y + 12;
    }
    const pairs = record.paired_count;
    const tail = Math.abs(record.x_count - record.y_count);
    const missing = tail ? ` · ${tail} unpaired ${record.x_count > record.y_count ? 'strain' : 'stress'}` : '';
    const sample = `${pairs} pair${pairs === 1 ? '' : 's'}${missing}`;
    const baseline = length(label, 8, true) + 37 + length(sample) > width ? y + 11 : y;
    sheet.text(left + width, baseline, sample, 7, 'end', {fill: muted});
    const origin = (record.calculated_y ? 'Calculated stress' : 'Supplied stress')
      + ' · ' + (record.calculated_x ? 'Calculated strain' : 'Supplied strain');
    sheet.text(left + 27, baseline + 10, origin, 6.7, 'start', {fill: muted});
    return baseline + 22;
  }

  function axes(sheet, items, left, top, width, height, overlay) {
    const records = items.map(item => item.record);
    const first = records[0];
    const limits = StudyCurves.bounds(records);
    const x = StudyCurves.scale(limits.x), y = StudyCurves.scale(limits.y);
    const plotLeft = left + 18 + Math.max(...y.ticks.map(tick => length(tick.label)));
    const right = left + width - Math.max(6, length(x.ticks.at(-1).label) / 2 + 1);
    const start = top + (y.factor ? 10 : 2);
    const bottom = start + height;
    const area = {left: plotLeft, top: start, bottom, right};
    const px = fraction => plotLeft + (right - plotLeft) * fraction;
    const py = fraction => bottom - height * fraction;
    // Keep ticks outside the traces. Reference lines mark interior zero crossings only.
    for (const tick of x.ticks) {
      const at = px(tick.position);
      if (tick.label === '0' && tick.position > 0) sheet.line(at, start, at, bottom, '#a0acb7', .48);
      sheet.line(at, bottom, at, bottom + 3);
      sheet.text(at, bottom + 11, tick.label, 7, 'middle');
    }
    for (const tick of y.ticks) {
      const at = py(tick.position);
      if (tick.label === '0' && tick.position > 0) sheet.line(plotLeft, at, right, at, '#a0acb7', .48);
      sheet.line(plotLeft - 3, at, plotLeft, at);
      sheet.text(plotLeft - 5, at + 2.4, tick.label, 7, 'end');
    }
    sheet.line(plotLeft, start, plotLeft, bottom);
    sheet.line(plotLeft, bottom, right, bottom);
    if (y.factor) sheet.text(plotLeft, start - 8, y.factor, 7);
    if (x.factor) sheet.text(right, bottom + 21, x.factor, 7, 'end');
    const notes = [];
    function title(axis, name, available, x, y) {
      const vertical = axis === 'y';
      const symbol = vertical ? 'σ' : 'ε';
      const component = first.component === 'equivalent' ? 'eq' : first.component;
      const unit = StudyCurves.unitLabel(first, axis);
      const suffix = ' (' + unit + ')';
      const fits = length(name + ' ' + symbol + component + suffix, 7.5) + 2 <= available;
      if (!fits) notes.push(name + suffix);
      const node = sheet.text(x, y, name, 7.5, 'middle', vertical ? {transform: `rotate(-90 ${x} ${y})`} : {});
      const span = (text, attributes) => {
        const part = document.createElementNS(node.namespaceURI, 'tspan');
        for (const [attribute, value] of Object.entries(attributes)) part.setAttribute(attribute, value);
        part.textContent = text;
        node.append(part);
      };
      span(' ' + symbol, {'font-family':'Times New Roman, serif', 'font-style':'italic', 'font-size':9});
      span(component, {'font-size':6, dy:2});
      if (fits) span(suffix, {dy:-2});
    }
    title('y', 'Stress', height, left + 6, (start + bottom) / 2);
    title('x', first.strain === 'plastic' ? 'Plastic strain' : 'Total strain',
      right - plotLeft - (x.factor ? 2 * length(x.factor) + 8 : 0), (plotLeft + right) / 2, bottom + 24);
    for (const {record, index} of items) {
      const points = StudyCurves.projected(record, limits, area);
      if (StudyCurves.singlePosition(points)) {
        sheet.add('circle', {cx: points[0].x, cy: points[0].y, r: 1.8, fill: StudyCurves.palette[index]});
      } else {
        const d = points.map(({x, y}, i) => (i ? 'L' : 'M') + x.toFixed(5) + ' ' + y.toFixed(5)).join('');
        sheet.add('path', {d, fill: 'none', ...style(index, overlay)});
      }
    }
    let end = bottom + 30;
    for (const text of notes) {
      for (const line of wrap(text, width - 2, 6.7)) {
        sheet.text(left, end + 6, line, 6.7, 'start', {fill: muted});
        end += 9;
      }
    }
    return end;
  }

  function exportCurves(payload, overlay, {example = false} = {}) {
    if (overlay && !StudyCurves.canOverlay(payload)) return;
    const items = payload.records.map((record, index) => ({record, index, ready: StudyCurves.hasCurve(record)}));
    const count = items.filter(item => item.ready).length;
    if (!count) return;
    const strain = payload.strain === 'plastic' ? 'plastic strain' : 'total strain';
    const title = payload.component === 'equivalent' ? 'Equivalent stress and ' + strain
      : 'Stress and ' + strain + ' · ' + payload.component;
    const view = overlay ? 'Shared axes' : 'Independent axes';
    const exampleLabel = example ? 'Synthetic example · ' : '';
    FigureExport.open({
      title, name: example ? 'synthetic-example' : `study-${payload.component}-${payload.strain}-${overlay ? 'overlay' : 'panels'}`,
      width: overlay ? 85 : 180,
      labels: example ? {A: payload.records[0].printLabel, B: payload.records[1].printLabel} : {},
      scope: example ? 'Synthetic example. Both curves use invented values for practice.'
        : `${view}. Source titles stay out of downloads. Check for private data before sharing.`,
      note: example ? 'The labels show the two recorded temperatures. Try editing them or switching to grayscale.'
        : 'The figure uses every paired sample in recorded order. Highlighting does not remove other curves. Source records retain the full series.',
      draw(sheet) {
        const top = sheet.heading(title, `${exampleLabel}${view} · ${count} of ${items.length} records with paired samples`);
        const overlaps = [];
        let end = top;
        if (overlay) {
          const first = payload.records[0];
          const common = payload.records.every(record =>
            ['x_count', 'y_count', 'calculated_x', 'calculated_y'].every(key => record[key] === first[key]));
          if (common) {
            const widest = Math.max(...items.map(({index}) => {
              const code = String.fromCharCode(65 + index);
              return length(sheet.edits.get(code) || code, 8, true) + 34;
            }));
            const columns = Math.max(1, Math.min(items.length, Math.floor(sheet.inner / widest)));
            const column = sheet.inner / columns;
            for (const [i, item] of items.entries()) {
              legend(sheet, item, sheet.pad + (i % columns) * column, end + Math.floor(i / columns) * 13, column, true, true);
            }
            end += Math.ceil(items.length / columns) * 13;
            const tail = Math.abs(first.x_count - first.y_count);
            const extra = tail ? ' · ' + tail + ' unpaired ' + (first.x_count > first.y_count ? 'strain' : 'stress') : '';
            const source = (first.calculated_y ? 'Calculated stress' : 'Supplied stress')
              + ' · ' + (first.calculated_x ? 'Calculated strain' : 'Supplied strain');
            const paired = first.paired_count + (first.paired_count === 1 ? ' pair' : ' pairs') + ' per curve' + extra;
            end = sheet.paragraph(end, source + ' · ' + paired) + 3;
          } else for (const item of items) end = legend(sheet, item, sheet.pad, end, sheet.inner, true);
          for (const group of StudyCurves.overlaps(payload.records)) {
            const names = group.map(index => sheet.labels.get(String.fromCharCode(65 + index)).label).join(', ');
            const text = names + ' overlap at every paired sample.';
            overlaps.push(text);
            end = sheet.paragraph(end, text) + 5;
          }
          end = axes(sheet, items, sheet.pad, end, sheet.inner, sheet.mm === 85 ? 120 : 198, true);
        } else {
          const columns = sheet.mm === 85 ? 1 : 2;
          const gap = 16;
          const width = (sheet.inner - gap * (columns - 1)) / columns;
          const height = sheet.mm === 85 && items.length > 2 ? 80 : 120;
          for (let i = 0; i < items.length; i += columns) {
            const row = items.slice(i, i + columns);
            const left = col => sheet.pad + (width + gap) * col;
            const y = Math.max(...row.map((item, col) => legend(sheet, item, left(col), end, width, false)));
            end = Math.max(...row.map((item, col) => item.ready
              ? axes(sheet, [item], left(col), y, width, height, false) : y)) + 11;
          }
        }
        const note = 'Samples follow recorded order. Units are unchanged.' +
          (items.some(({record, ready}) => ready && record.x_count !== record.y_count) ? ' Unpaired values are excluded.' : '');
        const series = items.map(({index, record, ready}) => {
          const label = sheet.labels.get(String.fromCharCode(65 + index)).label;
          if (!ready) return `No paired curve is available for ${label}.`;
          const x = StudyCurves.unitLabel(record, 'x');
          const y = StudyCurves.unitLabel(record, 'y');
          const pairs = record.paired_count === 1 ? '1 pair' : record.paired_count + ' pairs';
          return `${label} (${pairs}) shows ${record.calculated_y ? 'calculated' : 'supplied'} stress (${y})` +
            ` against ${record.calculated_x ? 'calculated' : 'supplied'} strain (${x === '−' ? 'dimensionless' : x}).`;
        });
        sheet.setCaption(exampleLabel + title + '.', overlay ? 'All curves share the same axes.' : 'Panels have independent axes.',
          ...series, ...overlaps, note);
        if (sheet.includeNote) end = sheet.paragraph(end + 5, note) - 6;
        sheet.finish(end);
      },
    });
  }

  window.StudyFigures = {exportCurves};
})();
