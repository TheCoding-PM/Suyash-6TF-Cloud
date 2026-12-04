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
  if (open) (fill ? editor.elements.fill_date : editor.elements.symbol).focus();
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

const signedMoney = new Intl.NumberFormat('en-IN', {style: 'currency', currency: 'INR', signDisplay: 'exceptZero'});
const signedPct = new Intl.NumberFormat('en-IN', {
  minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: 'exceptZero',
});

function displayGain(value, percent = false) {
  if (value == null) return '—';
  return percent ? signedPct.format(value) + '%' : signedMoney.format(value);
}

function gainTone(value) {
  return Number(value) > 0 ? 'gain-positive' : Number(value) < 0 ? 'gain-negative' : '';
}

function textElement(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function cardTable(title, headers, rows) {
  const wrapper = document.createElement('div');
  wrapper.className = 'scroll';
  wrapper.tabIndex = 0;
  wrapper.setAttribute('role', 'region');
  wrapper.setAttribute('aria-label', title);
  const table = document.createElement('table');
  const head = table.createTHead().insertRow();
  for (const label of headers) {
    const header = textElement('th', label);
    header.scope = 'col';
    head.append(header);
  }
  const body = table.createTBody();
  for (const values of rows) {
    const row = body.insertRow();
    for (const value of values) {
      const cell = row.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value;
    }
  }
  wrapper.append(table);
  return wrapper;
}

function renderHoldingCards(portfolio, fills) {
  const container = document.getElementById('holding-cards');
  const openDetails = new Set([...container.querySelectorAll('details[open]')].map(node => node.dataset.symbol));
  const byETF = new Map();
  for (const fill of fills) {
    if (!byETF.has(fill.symbol)) byETF.set(fill.symbol, []);
    byETF.get(fill.symbol).push(fill);
  }
  container.replaceChildren();
  for (const holding of portfolio.cards) {
    const card = document.createElement('article');
    card.className = 'holding-card';
    const header = document.createElement('div');
    header.className = 'holding-card-header';
    header.append(textElement('h3', holding.symbol),
      textElement('p', holding.close_date ? 'Close ' + money.format(holding.close) + ' · ' + holding.close_date : 'No saved closing price'));
    const facts = document.createElement('dl');
    facts.className = 'holding-card-facts';
    for (const [label, value, tone] of [
      ['Open quantity', holding.unmatched ? '—' : decimals.format(holding.quantity)],
      ['Invested', holding.unmatched ? '—' : money.format(holding.invested)],
      ['Market value', holding.market_value == null ? '—' : money.format(holding.market_value)],
      ['Unrealized gain / loss', displayGain(holding.unrealized) + (holding.unrealized_pct == null ? '' : ' · ' + displayGain(holding.unrealized_pct, true)), gainTone(holding.unrealized)],
    ]) {
      const item = document.createElement('div');
      item.append(textElement('dt', label), textElement('dd', value, tone));
      facts.append(item);
    }
    card.append(header, facts);
    if (holding.unmatched) card.append(textElement('p', 'Some sells have no matching purchases. Upload earlier fills to complete the cost history.', 'empty'));
    if (holding.purchases.length) card.append(cardTable(holding.symbol + ' purchases', [
      'Buy date', 'Buy price', 'Bought', 'Remaining', 'Gain / loss (₹)', 'Gain / loss (%)',
    ], holding.purchases.map(lot => [
      lot.date, money.format(lot.price), decimals.format(lot.bought), holding.unmatched ? '—' : decimals.format(lot.remaining),
      textElement('span', displayGain(lot.unrealized), gainTone(lot.unrealized)),
      textElement('span', displayGain(lot.unrealized_pct, true), gainTone(lot.unrealized_pct)),
    ])));
    const transactions = document.createElement('details');
    transactions.dataset.symbol = holding.symbol;
    transactions.open = openDetails.has(holding.symbol);
    const rows = byETF.get(holding.symbol) || [];
    transactions.append(textElement('summary', 'Transactions (' + rows.length + ')'),
      cardTable(holding.symbol + ' transactions', ['Date', 'Side', 'Quantity', 'Fill price', 'Trade value', 'Reference'],
        rows.map(fill => [fill.fill_date, fill.side, decimals.format(fill.quantity), money.format(fill.fill_price),
          money.format(fill.trade_value), fill.trade_id])));
    card.append(transactions);
    container.append(card);
  }
  if (!portfolio.cards.length) container.append(textElement('p', 'Add a fill or upload a Zerodha Tradebook to see ETF cards.', 'empty'));
}

function renderPortfolio(portfolio) {
  document.getElementById('portfolio-invested').textContent = money.format(portfolio.invested);
  document.getElementById('portfolio-value').textContent = money.format(portfolio.market_value);
  document.getElementById('portfolio-date').textContent = 'Latest saved session: ' + portfolio.session;
  const gain = document.getElementById('portfolio-gain');
  gain.textContent = displayGain(portfolio.unrealized) + (portfolio.unrealized_pct == null ? '' : ' · ' + displayGain(portfolio.unrealized_pct, true));
  gain.classList.remove('gain-positive', 'gain-negative');
  if (gainTone(portfolio.unrealized)) gain.classList.add(gainTone(portfolio.unrealized));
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
  renderHoldingCards(data.portfolio_summary, data.fill_history);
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
    add.focus();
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
