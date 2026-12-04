for (const table of document.querySelectorAll('table[data-table-name]')) {
  const wrapper = table.closest('.scroll');
  wrapper.tabIndex = 0;
  wrapper.setAttribute('role', 'region');
  wrapper.setAttribute('aria-label', table.dataset.tableName + ' table');
}

for (const table of document.querySelectorAll('table[data-filter-column]')) {
  const wrapper = table.closest('.scroll');
  const body = table.tBodies[0];
  const column = Number(table.dataset.filterColumn);
  const width = table.tHead.rows[0].cells.length;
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

  const noMatches = document.createElement('tr');
  const empty = noMatches.insertCell();
  empty.colSpan = width;
  empty.className = 'empty';
  empty.textContent = 'No rows match your filters.';
  noMatches.hidden = true;
  table.createTFoot();
  table.tFoot.append(noMatches);

  const cellLabel = row => row.cells[column].textContent.trim();

  function update() {
    const rows = [...body.rows].filter(row => row.cells.length === width);
    const selected = selector.value;
    const values = [...new Set(rows.map(cellLabel).filter(Boolean))].sort();
    const previous = Array.from(selector.options, option => option.value).slice(1);
    if (values.length !== previous.length || values.some((value, index) => value !== previous[index]) || !selector.options.length) {
      selector.replaceChildren(new Option('All', ''), ...values.map(value => new Option(value, value)));
      if (values.includes(selected)) selector.value = selected;
    }
    const query = search.value.trim().toLowerCase();
    let visible = 0;
    for (const row of rows) {
      const searchable = Array.from(row.cells, cell => cell.textContent.trim()).join(' ').toLowerCase();
      const match = (!query || searchable.includes(query)) && (!selector.value || cellLabel(row) === selector.value);
      row.hidden = !match;
      visible += Number(match);
    }
    count.textContent = visible + ' of ' + rows.length + ' rows';
    noMatches.hidden = !rows.length || visible > 0;
    controls.hidden = !rows.length;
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
