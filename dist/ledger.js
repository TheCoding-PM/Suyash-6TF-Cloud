const editor = document.getElementById('editor');
const statusMessage = document.getElementById('ledger-status');
const save = document.getElementById('save-fill');
const cancel = document.getElementById('cancel-edit');
let data;
let editing;
let busy = false;

async function request(change) {
  const response = await fetch(change ? '/api/ledger' : '/api/dashboard', change ? {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(change),
  } : {});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Unable to load the ledger.');
  return result;
}

function setEditing(fill) {
  editing = fill;
  editor.reset();
  document.getElementById('editor-title').textContent = fill ? 'Edit fill' : 'Add a fill';
  save.textContent = fill ? 'Save changes' : 'Add fill';
  cancel.hidden = !fill;
  if (fill) {
    for (const [name, value] of Object.entries(fill)) {
      if (editor.elements.namedItem(name)) editor.elements[name].value = value;
    }
    editor.elements.fill_date.focus();
  }
}

function button(label, action) {
  const control = document.createElement('button');
  control.type = 'button';
  control.className = 'secondary-button';
  control.textContent = label;
  control.addEventListener('click', action);
  return control;
}

function render() {
  const rows = [...data.fills].reverse().map(fill => {
    const row = document.createElement('tr');
    for (const value of [fill.fill_date, fill.symbol, fill.side, fill.slot_id, fill.quantity,
      fill.fill_price, fill.charges ?? '0', fill.trade_id, fill.origin === 'EXISTING' ? 'Existing holding' : 'Kite', fill.notes || '—']) {
      row.insertCell().textContent = value;
    }
    const actions = document.createElement('div');
    actions.className = 'action-row';
    row.insertCell().append(actions);
    actions.append(button('Edit', () => setEditing(fill)),
      button('Delete', () => {
        if (window.confirm('Delete the fill ' + fill.trade_id + '?')) {
          mutate({action: 'delete', original_id: fill.trade_id, original: fill}, 'Fill deleted.');
        }
      }));
    return row;
  });
  if (!rows.length) {
    const row = document.createElement('tr');
    const cell = row.insertCell();
    cell.colSpan = 11;
    cell.textContent = 'No fills recorded.';
    rows.push(row);
  }
  document.getElementById('ledger-rows').replaceChildren(...rows);
  document.getElementById('portfolio-status').textContent =
    data.fills.length + ' fills · ' + data.free_slots.length + ' of 25 slots free';
  const symbols = Object.keys(data.signals).sort();
  editor.elements.symbol.replaceChildren(new Option('Choose ETF', ''), ...symbols.map(symbol => new Option(symbol)));
}

async function mutate(change, success) {
  if (busy) return;
  busy = save.disabled = true;
  try {
    data = await request(change);
    render();
    setEditing();
    statusMessage.classList.remove('error');
    statusMessage.textContent = success;
  } catch (error) {
    statusMessage.classList.add('error');
    statusMessage.textContent = error.message;
  } finally {
    busy = save.disabled = false;
  }
}

editor.addEventListener('submit', event => {
  event.preventDefault();
  const fill = Object.fromEntries(new FormData(editor));
  mutate(editing ? {action: 'update', original_id: editing.trade_id, original: editing, fill}
    : {action: 'create', fill}, editing ? 'Fill updated.' : 'Fill added.');
});
cancel.addEventListener('click', () => setEditing());
document.getElementById('export-ledger').addEventListener('click', () => {
  if (!data) return;
  const file = new Blob([JSON.stringify({version: 1, fills: data.fills}, null, 2)], {type: 'application/json'});
  const url = URL.createObjectURL(file);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'suyash-ledger-' + new Date().toISOString().slice(0, 10) + '.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
document.getElementById('restore-ledger').addEventListener('change', async event => {
  const file = event.target.files[0];
  event.target.value = '';
  if (!file || !data) return;
  try {
    const backup = JSON.parse(await file.text());
    if (backup.version !== 1 || !Array.isArray(backup.fills)) throw new Error('Choose a ledger backup exported by this dashboard.');
    if (window.confirm('Replace the current ledger with ' + backup.fills.length + ' saved fills?')) {
      await mutate({action: 'restore', fills: backup.fills, original: data.fills}, 'Ledger restored.');
    }
  } catch (error) {
    statusMessage.classList.add('error');
    statusMessage.textContent = error.message;
  }
});
request().then(result => { data = result; render(); }).catch(error => { statusMessage.textContent = error.message; });
