const editor = document.getElementById('editor');
const statusMessage = document.getElementById('ledger-status');
const save = document.getElementById('save-fill');
const cancel = document.getElementById('cancel-edit');
const add = document.getElementById('add-fill');
const editorPanel = document.getElementById('editor-panel');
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

function setEditing(fill, open = Boolean(fill)) {
  editorPanel.hidden = !open;
  add.setAttribute('aria-expanded', String(open));
  editing = fill;
  editor.reset();
  document.getElementById('editor-title').textContent = fill ? 'Edit fill' : 'Add a fill';
  save.textContent = fill ? 'Save changes' : 'Add fill';
  cancel.hidden = !open;
  if (fill) {
    for (const [name, value] of Object.entries(fill)) {
      if (editor.elements.namedItem(name)) editor.elements[name].value = value;
    }
  }
  if (open) editor.elements.fill_date.focus();
}

function button(label, action) {
  const control = document.createElement('button');
  control.type = 'button';
  control.className = 'secondary-button';
  control.textContent = label;
  control.addEventListener('click', action);
  return control;
}

const money = new Intl.NumberFormat('en-IN', {style: 'currency', currency: 'INR'});
const decimals = new Intl.NumberFormat('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2});

function renderPortfolio(portfolio) {
  document.getElementById('portfolio-invested').textContent = money.format(portfolio.invested);
  document.getElementById('portfolio-value').textContent = money.format(portfolio.market_value);
  document.getElementById('portfolio-date').textContent = 'Latest saved session: ' + portfolio.session;
  document.getElementById('portfolio-gain').textContent =
    portfolio.unrealized == null ? '—' : money.format(portfolio.unrealized);
  document.getElementById('portfolio-note').textContent = [
    portfolio.stale.length ? 'Earlier closes used for ' + portfolio.stale.join(', ') + '.' : '',
    portfolio.missing.length ? 'Valuation excludes ETFs without a saved close: ' + portfolio.missing.join(', ') + '.' : '',
    portfolio.unmatched.length ? 'Totals exclude trades with missing purchase history: ' + portfolio.unmatched.join(', ') + '.' : '',
  ].filter(Boolean).join(' ');
}

function render() {
  document.getElementById('tradebook-buy-value').textContent = money.format(data.tradebook_buy_value);
  const rows = data.fill_history.map(({trade_value, ...fill}) => {
    const imported = fill.origin === 'TRADEBOOK';
    const row = document.createElement('tr');
    for (const value of [fill.fill_date, fill.symbol, fill.side, decimals.format(fill.quantity),
      decimals.format(fill.fill_price), money.format(trade_value), imported ? '—' : decimals.format(fill.charges ?? 0), fill.trade_id,
      imported ? 'Zerodha CSV' : fill.origin === 'EXISTING' ? 'Existing holding' : 'Kite',
      imported ? 'Order #' + fill.order_id : fill.notes || '—' ]) {
      row.insertCell().textContent = value;
    }
    if (imported) {
      row.insertCell().textContent = '—';
      return row;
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
    data.fill_history.length + ' fills in history';
  renderPortfolio(data.portfolio_summary);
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
  if (editing?.slot_id != null) fill.slot_id = editing.slot_id;
  mutate(editing ? {action: 'update', original_id: editing.trade_id, original: editing, fill}
    : {action: 'create', fill}, editing ? 'Fill updated.' : 'Fill added.');
});
add.addEventListener('click', () => setEditing(undefined, editorPanel.hidden));
cancel.addEventListener('click', () => { setEditing(); add.focus(); });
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
