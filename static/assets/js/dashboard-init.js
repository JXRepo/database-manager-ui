document.addEventListener('submit', event => {
  const prompt = event.submitter?.dataset.confirmDelete;
  if (prompt && !window.confirm(prompt)) event.preventDefault();
});

layout_change('light');
change_box_container('false');
layout_caption_change('true');
preset_change('preset-1');
layout_theme_sidebar_change('false');
