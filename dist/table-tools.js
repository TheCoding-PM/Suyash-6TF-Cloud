for (const table of document.querySelectorAll('table[data-filter-column]')) {
  const wrapper = table.closest('.scroll');
  const body = table.tBodies[0];
  const column = Number(table.dataset.filterColumn);
  const controls = document.createElement('div');
  controls.className = 'table-tools';
  const search = document.createElement('input');
  search.type = 'search';
  search.placeholder = 'Search rows';
  const selector = document.createElement('select');
  const count = document.createElement('small');
  count.setAttribute('role', 'status');
  const reset = document.createElement('button');
  reset.type = 'button';
  reset.textContent = 'Clear';
  reset.className = 'secondary-button';
  const label = (text, control) => {
    const node = document.createElement('label');
    node.append(text, control);
    return node;
  };
  controls.append(label('Search', search), label(table.dataset.filterLabel, selector), reset, count);
  wrapper.before(controls);

  const cellLabel = row => row.cells[column].textContent.trim();
  function update() {
    const rows = [...body.rows].filter(row => row.cells.length === table.tHead.rows[0].cells.length);
    const selected = selector.value;
    const values = [...new Set(rows.map(cellLabel).filter(Boolean))].sort();
    selector.replaceChildren(new Option('All', ''), ...values.map(value => new Option(value, value)));
    if (values.includes(selected)) selector.value = selected;
    const query = search.value.trim().toLowerCase();
    let visible = 0;
    for (const row of rows) {
      const match = (!query || row.textContent.toLowerCase().includes(query))
        && (!selector.value || cellLabel(row) === selector.value);
      row.hidden = !match;
      visible += Number(match);
    }
    count.textContent = rows.length && !visible ? 'No matching rows' : visible + ' of ' + rows.length + ' rows';
    reset.disabled = !query && !selector.value;
  }
  search.addEventListener('input', update);
  selector.addEventListener('change', update);
  reset.addEventListener('click', () => {
    search.value = selector.value = '';
    update();
    search.focus();
  });
  new MutationObserver(update).observe(body, {childList: true});
  update();
}
