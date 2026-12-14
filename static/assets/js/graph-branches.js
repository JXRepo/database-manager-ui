// Folding is a presentation of the original tree. Proxies never become data nodes.
window.createGraphBranches = (graph, nodes, edges, layouts, onChange) => {
  const root = nodes[0];
  const byId = new Map(nodes.map(node => [node.dataset.node, node]));
  const children = new Map(nodes.map(node => [node, []]));
  const parents = new Map();
  for (const edge of edges) {
    const source = byId.get(edge.dataset.source);
    const target = byId.get(edge.dataset.target);
    children.get(source).push(target);
    parents.set(target, source);
  }

  const groups = [];
  const membership = new Map();
  const outputs = new Map();
  const addGroup = (name, members, trigger) => {
    const group = {name, members, trigger, open: false};
    for (const member of members) membership.set(member, group);
    groups.push(group);
    return group;
  };
  const makeText = (x, y, text) => {
    const label = document.createElementNS('http://www.w3.org/2000/svg', 'text');
    label.setAttribute('x', x);
    label.setAttribute('y', y);
    label.textContent = text;
    return label;
  };
  const types = [
    ['loading', 'Loading conditions', 2], ['snapshot', 'Microstructure snapshots', 3],
    ['reference', 'References', 3], ['phase', 'Phase entries', 16],
    ['creator', 'Creators', 4], ['software', 'Software entries', 4], ['job', 'Jobs', 3],
  ];
  for (const [kind, name, threshold] of types) {
    const members = nodes.filter(node => node.dataset.kind === kind);
    if (members.length < threshold) continue;
    const first = members[0];
    const proxy = document.createElementNS('http://www.w3.org/2000/svg', 'a');
    proxy.dataset.fold = kind;
    proxy.dataset.foldTarget = first.dataset.node;
    proxy.setAttribute('class', 'graph-fold-card');
    proxy.setAttribute('href', first.getAttribute('href'));
    proxy.setAttribute('aria-label', `Show ${members.length} ${name.toLowerCase()}`);
    const rect = first.querySelector('rect').cloneNode();
    rect.setAttribute('height', 80);
    proxy.append(rect, makeText(14, 26, name), makeText(14, 55, `+  Show ${members.length}`));
    first.parentNode.append(proxy);
    const group = addGroup(name, members, proxy);
    proxy.addEventListener('click', event => {
      event.preventDefault();
      group.open = true;
      onChange(first);
    });
  }
  for (const node of nodes) {
    const members = children.get(node);
    if (node.dataset.kind !== 'output' || members.length < 2) continue;
    const group = addGroup(node.querySelector('.relationship-label').textContent.trim(), members, node);
    outputs.set(node, group);
    const count = makeText(218, 18, '');
    count.setAttribute('class', 'graph-fold-count');
    count.setAttribute('text-anchor', 'end');
    node.append(count);
    group.count = count;
  }
  if (!groups.length) return null;
  const expand = graph.querySelector('#graph-expand-all');
  const collapse = graph.querySelector('#graph-collapse-all');
  const collapseGroup = graph.querySelector('#graph-collapse-group');
  let currentGroup;
  collapseGroup.addEventListener('click', () => {
    if (!currentGroup) return;
    currentGroup.open = false;
    onChange(parents.get(currentGroup.members[0]));
  });
  expand.hidden = collapse.hidden = false;
  expand.addEventListener('click', () => {
    groups.forEach(group => { group.open = true; });
    onChange(root);
  });
  collapse.addEventListener('click', () => {
    groups.forEach(group => { group.open = false; });
    onChange(root);
  });
  const reveal = (node, toggle) => {
    let changed = false;
    for (let item = node; item; item = parents.get(item)) {
      const group = membership.get(item);
      if (group && !group.open) {
        group.open = changed = true;
      }
    }
    const group = outputs.get(node);
    if (group && toggle) {
      group.open = !group.open;
      changed = true;
    }
    currentGroup = group?.open ? group : membership.get(node) || membership.get(parents.get(node));
    collapseGroup.hidden = !currentGroup;
    if (currentGroup) collapseGroup.textContent = `Collapse ${currentGroup.name.toLowerCase()}`;
    return changed;
  };

  const layout = view => {
    const full = layouts[view];
    const proxies = new Set();
    for (const group of groups) {
      if (group.count) {
        group.count.textContent = `${group.open ? '−' : '+'} ${group.members.length}`;
        group.trigger.setAttribute('aria-expanded', String(group.open));
      } else {
        group.trigger.style.display = group.open ? 'none' : '';
        if (!group.open) proxies.add(group.members[0]);
      }
    }
    expand.disabled = groups.every(group => group.open);
    collapse.disabled = groups.every(group => !group.open);
    const positions = {};
    const visible = new Set();
    const columns = [[], []];
    for (const node of nodes) {
      const group = membership.get(node);
      const parent = parents.get(node);
      const hidden = (group && !group.open) || (parent && (!visible.has(parent) || proxies.has(parent)));
      node.style.display = hidden ? 'none' : '';
      if (hidden && !proxies.has(node)) continue;
      visible.add(node);
      if (parent === root) {
        const left = full.positions[node.dataset.node].x < full.positions[root.dataset.node].x;
        columns[left ? 0 : 1].push(node);
      }
    }
    const folded = groups.filter(group => !group.open).length;
    graph.querySelector('.relationship-count').textContent =
      `${visible.size - proxies.size} of ${nodes.length} nodes` +
      (folded ? ` · ${folded} folded group${folded === 1 ? '' : 's'}` : '');
    edges.forEach(edge => {
      edge.style.display = visible.has(byId.get(edge.dataset.target)) ? '' : 'none';
    });
    if (expand.disabled) return full;

    // Keep siblings together, reserving vertical space only for visible descendants.
    const heightOf = node => proxies.has(node) ? 80 : full.positions[node.dataset.node].height;
    const gap = 16;
    const spans = columns.map((column, side) => {
      let y = 0;
      for (const node of column) {
        const descendants = children.get(node).filter(child => visible.has(child));
        let cursor = y;
        for (const child of descendants) {
          const height = heightOf(child);
          positions[child.dataset.node] = {x: 842, y: cursor, height};
          cursor += height + gap;
        }
        const height = heightOf(node);
        const span = Math.max(height, cursor - y - gap);
        positions[node.dataset.node] = {x: side ? 568 : 20, y: y + (span - height) / 2, height};
        y += span + gap;
      }
      return y - gap;
    });
    const height = Math.max(220, heightOf(root), ...spans) + 32;
    columns.forEach((column, side) => {
      for (const node of column) {
        for (const part of [node, ...children.get(node)]) {
          if (visible.has(part)) positions[part.dataset.node].y += (height - spans[side]) / 2;
        }
      }
    });
    positions[root.dataset.node] = {x: 294, y: (height - heightOf(root)) / 2, height: heightOf(root)};
    const paths = edges.map(edge => {
      const parent = positions[edge.dataset.source];
      const child = positions[edge.dataset.target];
      if (!child) return '';
      const x = parent.x + (parent.x < child.x ? 232 : 0);
      const y = parent.y + parent.height / 2;
      const endX = child.x + (parent.x < child.x ? 0 : 232);
      const endY = child.y + 14;
      const mid = (x + endX) / 2;
      return `M ${x} ${y} C ${mid} ${y}, ${mid} ${endY}, ${endX} ${endY}`;
    });
    return {positions, paths, width: Object.values(positions).reduce((max, p) => Math.max(max, p.x + 252), 0), height};
  };
  return {layout, reveal};
};
