const ORIENTATION_FIELDS = [
  ['purpose', 'Purpose'],
  ['state', 'Current step'],
  ['attention', 'Needs attention'],
  ['nextAction', 'Next action'],
];

function setText(node, text) {
  if (node.textContent !== text) node.textContent = text;
}

export function renderOrientation(container, model) {
  for (const [field, label] of ORIENTATION_FIELDS) {
    let node = container.querySelector(`[data-orientation="${field}"]`);
    if (!node) {
      node = container.ownerDocument.createElement('p');
      node.dataset.orientation = field;
      container.append(node);
    }
    setText(node, `${label}: ${model[field] || 'unknown'}`);
  }
  const role = model.alert ? 'alert' : 'status';
  if (container.getAttribute('role') !== role) container.setAttribute('role', role);
}
