document.addEventListener('submit', event => {
  const prompt = event.submitter?.dataset.confirmDelete;
  if (prompt && !window.confirm(prompt)) event.preventDefault();
});

layout_change('light');
change_box_container('false');
layout_caption_change('true');
preset_change('preset-1');
layout_theme_sidebar_change('false');

// Keep the original field so browser autofill and server validation share the same value.
for (const field of document.querySelectorAll('input[type=password].form-control')) {
  const wrap = document.createElement('div');
  wrap.className = 'password-entry';
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'password-toggle';
  button.setAttribute('aria-controls', field.id);
  const icon = document.createElement('i');
  icon.setAttribute('aria-hidden', 'true');
  button.append(icon);
  field.before(wrap);
  wrap.append(field, button);

  function reveal(visible) {
    field.type = visible ? 'text' : 'password';
    const text = visible ? 'Hide password' : 'Show password';
    button.title = text;
    button.setAttribute('aria-label', text);
    icon.className = visible ? 'ti ti-eye-off' : 'ti ti-eye';
  }

  const conceal = () => reveal(false);
  conceal();
  button.addEventListener('click', () => reveal(field.type === 'password'));
  wrap.addEventListener('focusout', event => {
    if (!wrap.contains(event.relatedTarget)) conceal();
  });
  field.form?.addEventListener('submit', conceal, true);
  window.addEventListener('pagehide', conceal);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) conceal();
  });
}
