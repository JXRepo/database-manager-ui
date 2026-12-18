// Selections belong to the displayed page. Browsers can restore checked inputs on Back.
(() => {
  const toolbar = document.querySelector('.object-actions');
  if (!toolbar) return;
  const all = toolbar.querySelector('input[type=checkbox]');
  const fields = Array.from(document.querySelectorAll('input[name=selected_objects]'));
  const count = toolbar.querySelector('.selection-count');
  const clear = toolbar.querySelector('.selection-clear');
  const actions = toolbar.querySelectorAll('button[type=submit]');
  const compare = toolbar.querySelector('.selection-compare');
  const graph = toolbar.querySelector('[data-graph-limit]');
  const graphLabel = graph.textContent.trim();
  const reference = document.createElement('span');
  reference.className = 'selection-reference badge';
  reference.textContent = 'Reference';
  reference.title = 'First selected row in the comparison. You can change the reference in Study.';

  function update() {
    const selected = fields.filter(field => field.checked);
    const n = selected.length;
    const limit = Number(graph.dataset.graphLimit);
    const overLimit = n > limit;
    const canCompare = n >= 2 && n <= 4;
    all.checked = n === fields.length && n > 0;
    all.indeterminate = n > 0 && !all.checked;
    count.textContent = `${n} selected`;
    clear.hidden = n === 0;
    toolbar.classList.toggle('has-selection', n > 0);
    reference.remove();
    if (compare && canCompare) {
      selected[0].closest('.accordion-item').querySelector('.summary-title-row').prepend(reference);
    }
    graph.textContent = overLimit ? `Graph limit ${limit}` : graphLabel;
    graph.title = overLimit ? `Select up to ${limit} objects at a time.` : graphLabel;
    for (const action of actions) {
      action.disabled = !n || action.dataset.contextInvalid === 'true' ||
        (action === graph && overLimit) || (action === compare && !canCompare);
      if (action.dataset.confirmDelete) {
        action.dataset.confirmDelete = `Delete ${n} selected data object${n === 1 ? '' : 's'}? This cannot be undone.`;
      }
    }
  }

  function select(checked) {
    for (const field of fields) field.checked = checked;
    update();
  }

  all.addEventListener('change', () => select(all.checked));
  clear.addEventListener('click', () => {
    select(false);
    all.focus({preventScroll: true});
  });
  document.addEventListener('change', event => {
    if (event.target.name === 'selected_objects') update();
  });
  window.addEventListener('pageshow', update);
  update();
})();
