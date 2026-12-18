// Load the Study renderer only on request, using the same fixed file offered for download.
const button = document.querySelector('[data-figure=example]');
const status = document.querySelector('#example-status');
let example;

async function loadExample() {
  const [response] = await Promise.all([
    fetch(document.querySelector('#example-json').dataset.preview, {mode: 'same-origin', credentials: 'omit'}),
    import('./figure-files.js'), import('./study-curves.js'),
  ]);
  if (!response.ok) throw new Error('Example data unavailable');
  const records = (await response.json()).map(row => {
    const x = row.total_strain.equivalent_strain;
    const y = row.stress.equivalent_stress;
    if (row.units.Strain !== 1 || row.units.Stress !== 'MPa' || row.units.Temperature !== 'K' ||
        !Number.isFinite(row.global_temperature)) throw new Error('Unexpected units');
    return {
      component: 'equivalent', strain: 'total', state: 'ready', title: row.title,
      printLabel: row.global_temperature + ' K',
      x, y, x_count: x.length, y_count: y.length, paired_count: x.length,
      x_unit: '1', y_unit: row.units.Stress, calculated_x: false, calculated_y: false,
    };
  });
  const result = {component: 'equivalent', strain: 'total', overlay_allowed: true, records};
  if (records.length !== 2 || !StudyCurves.canOverlay(result)) throw new Error('Incomplete example');
  await import('./figure-export.js');
  await import('./study-figures.js');
  return result;
}

if (document.querySelector('#figure-dialog').showModal) {
  button.hidden = false;
  button.addEventListener('click', async () => {
    if (button.hasAttribute('aria-busy')) return;
    button.setAttribute('aria-busy', 'true');
    status.textContent = '';
    button.textContent = 'Preparing example…';
    try {
      example ??= await loadExample();
      StudyFigures.exportCurves(example, true, {example: true});
    } catch {
      status.textContent = 'Could not load the figure. Please retry or download the example JSON below.';
    } finally {
      button.textContent = 'Preview example figure';
      button.removeAttribute('aria-busy');
    }
  });
}
