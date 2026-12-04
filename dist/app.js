const byId = id => document.getElementById(id);
const fillForm = byId('fill');
const uploadForm = byId('upload');
const currency = new Intl.NumberFormat('en-IN', {
  style: 'currency', currency: 'INR', minimumFractionDigits: 2, maximumFractionDigits: 10,
});
const money = value => value == null ? '—' : currency.format(value);
const indiaDate = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit',
}).format(new Date());
let dashboard;
let refreshVersion = 0;
const istTimestamp = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short',
});
const timestamp = value => value ? istTimestamp.format(new Date(value)) + ' IST' : '—';

function element(tag, value, className) {
  const node = document.createElement(tag);
  node.textContent = value;
  if (className) node.className = className;
  return node;
}

function badge(label, tone) {
  return element('span', label, 'status ' + tone);
}

function table(id, rows, empty, columns) {
  const body = byId(id);
  body.replaceChildren();
  if (!rows.length) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = columns;
    cell.className = 'empty';
    cell.textContent = empty;
  }
  for (const row of rows) {
    const tr = body.insertRow();
    for (const value of row) {
      const cell = tr.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value;
    }
  }
}

function message(id, value, error = false) {
  const node = byId(id);
  node.textContent = value;
  node.hidden = !value;
  node.classList.toggle('error', error);
}

async function api(path, payload) {
  const response = await fetch(path, payload === undefined ? {} : {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Request failed.');
  return result;
}

const targetLabels = {
  TOUCHED: ['SELL-ALL · review target touch', 'sell'],
  BELOW_TARGET: ['HOLD', 'muted'],
  CHECK_INTRADAY_ORDER: ['Check intraday order', 'pending'],
  NO_BAR: ['No session bar', 'pending'],
  AWAITING_BHAVCOPY: ['Awaiting Bhavcopy', 'pending'],
};

const ruleLabels = {
  close_above_sma50: 'Close above SMA 50',
  sma50_rising_vs_3_sessions_ago: 'SMA 50 above 3 sessions ago',
  rsi14_rising_vs_10_sessions_ago: 'RSI 14 above 10 sessions ago',
  rsi14_at_most_70: 'RSI 14 at most 70',
};

function ruleSummary(signal) {
  const triggers = signal.trigger_pairs || [];
  if (!triggers.length) return signal.reason || '—';
  const details = element('details');
  details.append(element('summary', triggers.length + ' of ' + signal.qualified_pairs + ' pairs triggered'));
  details.append(element('p', triggers.map(pair => '(' + pair.sma_lag + ', ' + pair.rsi_lag + ') [' + pair.grade + ']').join(' · ')));
  return details;
}

function options(select, values, selected) {
  select.replaceChildren(...values.map(value => new Option(value, value)));
  if (values.includes(selected)) select.value = selected;
}

function previewTarget() {
  const controls = fillForm.elements;
  const preview = byId('fill-target-preview');
  const input = controls.fill_price.value.trim();
  preview.hidden = controls.side.value !== 'BUY' || !/^\d{1,12}(?:\.\d{1,8})?$/.test(input);
  if (preview.hidden) return;
  const scaled = value => {
    const [units, fraction = ''] = String(value).split('.');
    return BigInt(units + fraction.padEnd(8, '0'));
  };
  const draft = scaled(input);
  if (draft === 0n) { preview.hidden = true; return; }
  const highest = Object.values(dashboard.slots)
    .filter(lot => lot.symbol === controls.symbol.value)
    .reduce((current, lot) => scaled(lot.fill_price) > current ? scaled(lot.fill_price) : current, draft);
  const digits = (highest * 106n).toString().padStart(11, '0');
  const exact = digits.slice(0, -10) + '.' + digits.slice(-10).replace(/0+$/, '').padEnd(2, '0');
  preview.textContent = 'Sell-all target after this BUY: ₹' + exact;
}

function targetCell(price) {
  const box = element('div', '', 'target-cell');
  box.append(element('strong', money(price)));
  const button = element('button', 'Copy target', 'secondary-button');
  button.type = 'button';
  button.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(price);
      button.textContent = 'Copied';
    } catch {
      button.textContent = 'Copy ₹' + price + ' manually';
    }
  });
  box.append(button);
  return box;
}

function updateDueCountdown(node, today) {
  const days = Math.round((Date.parse(node.dataset.dueDate) - Date.parse(today)) / 86400000);
  const label = days > 0 ? '+' + days + (days === 1 ? ' day pending' : ' days pending')
    : days < 0 ? Math.abs(days) + (days === -1 ? ' day past estimate' : ' days past estimate')
    : 'estimated for today';
  node.textContent = '(' + label + ')';
}

function refreshDueCountdowns() {
  const today = new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(new Date());
  for (const node of document.querySelectorAll('[data-due-date]')) updateDueCountdown(node, today);
}

function timingCell(timing) {
  if (!timing?.median_date) return timing?.reason || 'No timing estimate';
  const box = element('div', '', 'timing-cell');
  const countdown = element('small', '');
  countdown.dataset.dueDate = timing.median_date;
  box.append(element('strong', timing.median_date), countdown);
  if (timing.source === 'historical_opens') {
    box.append(element('small', timing.hits + '/' + timing.entries + ' historical opens hit 6%'));
  }
  return box;
}

function refreshFillForm(preferredSlot) {
  const controls = fillForm.elements;
  const existing = controls.origin.value === 'EXISTING';
  if (existing) controls.side.value = 'BUY';
  byId('fill-side').hidden = existing;
  byId('fill-help').textContent = existing
    ? 'Enter the original purchase date, price per unit, and quantity you still own. Add each purchase lot separately.'
    : 'Use the details of a confirmed BUY or SELL from Kite.';
  byId('fill-date-label').textContent = existing ? 'Original purchase date' : 'Trade date';
  byId('fill-price-label').textContent = existing ? 'Original price per unit (₹)' : 'Fill price per unit (₹)';
  byId('fill-id-label').textContent = existing ? 'Reference (optional)' : 'Kite trade ID';
  byId('fill-submit').textContent = existing ? 'Add holding' : 'Record fill';
  controls.trade_id.required = !existing;
  const selling = controls.side.value === 'SELL';
  const free = dashboard.free_slots.map(String);
  if (existing) {
    const used = new Set(dashboard.fills.map(fill => String(fill.slot_id)));
    free.sort((left, right) => Number(used.has(left)) - Number(used.has(right)));
  }
  const slots = selling ? Object.keys(dashboard.slots) : free;
  options(controls.slot_id, slots, preferredSlot ?? controls.slot_id.value);
  const lot = dashboard.slots[controls.slot_id.value];
  const symbols = selling ? (lot ? [lot.symbol] : []) : Object.keys(dashboard.signals);
  options(controls.symbol, symbols, controls.symbol.value);
  fillForm.querySelector('button').disabled = !slots.length;
  previewTarget();
}

function renderImport(imported) {
  byId('last-import').textContent = timestamp(imported?.at);
  byId('import-trigger').textContent = imported?.trigger ?? '';
  byId('imported-session').textContent = imported?.session ?? '—';
  byId('import-missing').textContent = imported ? (imported.missing.join(', ') || 'None') : '—';
}

const signalLabels = {
  BUY: ['BUY', 'buy'],
  HOLD: ['HOLD', 'signal-hold'],
  NO_QUALIFIED_PAIR: ['No qualified pair', 'signal-no-pair'],
  UNAVAILABLE: ['Data unavailable', 'signal-unavailable'],
  AWAITING_CLOSE: ['Awaiting close', 'signal-awaiting'],
  INSUFFICIENT_HISTORY: ['Insufficient history', 'signal-unavailable'],
};

function signalCells(symbol, signal) {
  const [label, tone] = signalLabels[signal.signal] || [signal.signal, 'muted'];
  return [element('strong', symbol), badge(signal.buy_grade ? label + ' · ' + signal.buy_grade : label, tone),
    money(signal.close), money(signal.sma50), signal.rsi14?.toFixed(2) ?? '—', ruleSummary(signal)];
}

function renderUniverse(data) {
  const query = byId('etf-search').value.trim().toUpperCase();
  const status = byId('etf-filter').value;
  byId('favourites-filter').closest('label').hidden = Boolean(data.read_only);
  const favouritesFilter = data.read_only ? '' : byId('favourites-filter').value;
  const favourites = new Set(data.favourites);
  const entries = Object.entries(data.signals);
  const matches = entries.filter(([symbol, signal]) => (!status || signal.signal === status)
    && (!favouritesFilter || favourites.has(symbol) === (favouritesFilter === 'yes'))
    && (symbol + ' ' + data.etf_names[symbol]).toUpperCase().includes(query));
  byId('universe-count').textContent = matches.length + ' of ' + entries.length + ' ETFs · ' + data.session;
  table('universe-rows', matches.map(([symbol, signal]) => {
    const cells = signalCells(symbol, signal);
    const name = element('div', data.etf_names[symbol], 'etf-name');
    const title = element('div', '');
    title.append(cells[0], name);
    cells[0] = title;
    if (data.read_only) return ['—', ...cells, signal.history_sessions];
    const saved = favourites.has(symbol);
    const heart = element('button', saved ? '♥' : '♡', 'heart');
    heart.type = 'button';
    heart.dataset.favourite = symbol;
    heart.setAttribute('aria-pressed', String(saved));
    const action = (saved ? 'Remove ' : 'Add ') + symbol + (saved ? ' from favourites' : ' to favourites');
    heart.setAttribute('aria-label', action);
    heart.title = action;
    heart.addEventListener('click', async () => {
      heart.disabled = true;
      await setFavourite(symbol, !saved);
      heart.disabled = false;
      const replacement = [...document.querySelectorAll('[data-favourite]')].find(button => button.dataset.favourite === symbol);
      (replacement || byId('favourites-filter')).focus();
    });
    return [heart, ...cells, signal.history_sessions];
  }), 'No ETFs match these filters.', 8);
}

async function setFavourite(symbol, selected) {
  ++refreshVersion;
  message('favourite-message', '');
  try {
    render(await api('/api/favourites', {symbol, selected}));
    message('favourite-message', symbol + (selected ? ' added to favourites.' : ' removed from favourites.'));
  } catch (error) {
    message('favourite-message', error.message, true);
  } finally {
    ++refreshVersion;
  }
}

function renderSignals(data) {
  const missing = data.favourites.filter(symbol => data.missing_symbols.includes(symbol));
  const details = [data.favourites.length + ' favourites · ' + data.session + ' close'];
  if (missing.length) details.push('Missing candles for ' + missing.join(', '));
  byId('signal-detail').textContent = data.awaiting_session ? 'Awaiting final Bhavcopy for ' + data.session + '.' : details.join(' · ');
  const available = Object.keys(data.signals).filter(symbol => !data.favourites.includes(symbol));
  const select = byId('favourite-symbol');
  options(select, available, select.value);
  if (!available.length) select.append(new Option('No additional ETFs', ''));
  select.disabled = !available.length;
  byId('favourite-form').querySelector('button').disabled = !available.length;
  table('signal-rows', data.favourites.map(symbol => {
    const remove = element('button', 'Remove', 'secondary-button');
    remove.type = 'button';
    remove.setAttribute('aria-label', 'Remove ' + symbol + ' from favourites');
    remove.addEventListener('click', async () => {
      remove.disabled = true;
      await setFavourite(symbol, false);
      remove.disabled = false;
    });
    return [...signalCells(symbol, data.signals[symbol]), remove];
  }), 'Add an ETF to see its daily signal here.', 7);
  byId('passing-detail').textContent = 'For ' + (data.next_buy_session || 'the next session') + ' · based on the ' + data.session + ' close';
  table('passing-rows', data.next_session_buy_signals.map(symbol => {
    const estimate = data.buy_estimates?.[symbol];
    return [...signalCells(symbol, data.signals[symbol]),
      money(estimate?.indicative_target), timingCell(estimate?.timing_estimate)];
  }), data.awaiting_session ? 'Awaiting final Bhavcopy.' : 'No qualified pair triggered a BUY for this session.', 8);
}

function render(data) {
  dashboard = data;
  if (byId('universe-rows')) {
    renderUniverse(data);
    return;
  }
  byId('session').textContent = data.session;
  byId('source').textContent = data.awaiting_session ? 'Awaiting final Bhavcopy · latest data ' + data.available_session
    : data.uploads.includes(data.session) ? 'Bhavcopy imported' : 'Seeded from supplied history';
  renderImport(data.last_import);
  if (!uploadForm.elements.session.value) uploadForm.elements.session.value = data.session;
  byId('buy-count').textContent = data.awaiting_session ? '—' : data.next_session_buy_signals.length;
  byId('free-count').textContent = data.free_slots.length + ' / 25';
  byId('occupied').textContent = (25 - data.free_slots.length) + ' occupied';
  renderSignals(data);
  table('position-rows', Object.entries(data.positions).map(([symbol, position]) => [
    element('strong', symbol), position.open_lots, position.quantity, money(position.highest_fill_price),
    targetCell(position.sell_all_target), money(position.session_high), badge(...targetLabels[position.target_status]),
    timingCell(position.timing_estimate),
  ]), 'Record a buy or add a holding to see its sell-all target.', 8);
  byId('ledger-slot-summary').textContent = data.free_slots.length + ' free · ' + (25 - data.free_slots.length) + ' occupied';
  byId('slots').replaceChildren(...Array.from({length: 25}, (_, index) => {
    const slot = index + 1;
    const lot = data.slots[slot];
    const button = element('button', '', 'slot' + (lot ? ' occupied' : ''));
    button.type = 'button';
    button.append(element('span', 'Slot ' + String(slot).padStart(2, '0')),
      element('strong', lot?.symbol ?? 'Free'));
    if (lot) button.append(element('small', lot.quantity + ' × ' + money(lot.fill_price)));
    button.addEventListener('click', () => {
      if (lot) fillForm.elements.origin.value = 'KITE';
      fillForm.elements.side.value = lot ? 'SELL' : 'BUY';
      refreshFillForm(String(slot));
      fillForm.elements.fill_price.focus();
    });
    return button;
  }));
  byId('fill-count').textContent = '(' + data.fills.length + ')';
  table('fill-rows', [...data.fills].reverse().map(fill => [
    fill.fill_date, fill.trade_id, badge(fill.side, fill.side === 'BUY' ? 'buy' : 'sell'),
    fill.slot_id, fill.symbol, money(fill.fill_price), fill.quantity,
    fill.origin === 'EXISTING' ? 'Existing holding' : 'Kite fill',
  ]), 'No holdings or fills recorded.', 8);
  refreshFillForm();
  refreshDueCountdowns();
}

async function filePayload(file) {
  if (file.name.toLowerCase().endsWith('.zip')) {
    const url = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error('Could not read ' + file.name));
      reader.readAsDataURL(file);
    });
    return {name: file.name, data: url.split(',', 2)[1]};
  }
  return {name: file.name, data: await file.text()};
}

function handleSubmit(form, messageId, task) {
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('button');
    button.disabled = true;
    ++refreshVersion;
    message(messageId, '');
    try {
      await task();
    } catch (error) {
      message(messageId, error.message, true);
    } finally {
      ++refreshVersion;
      button.disabled = false;
      if (form === fillForm && dashboard) refreshFillForm();
    }
  });
}

if (uploadForm) {
  const bhavcopyInput = byId('bhavcopy');
  handleSubmit(uploadForm, 'upload-message', async () => {
    const files = [...bhavcopyInput.files];
    const session = uploadForm.elements.session.value;
    render(await api('/api/bhavcopy', {session, files: await Promise.all(files.map(filePayload))}));
    bhavcopyInput.value = '';
    message('upload-message', 'Imported ' + files.length + (files.length === 1 ? ' file.' : ' files.'));
  });

  handleSubmit(fillForm, 'fill-message', async () => {
    const fill = Object.fromEntries(new FormData(fillForm));
    render(await api('/api/fills', fill));
    for (const key of ['trade_id', 'fill_price', 'quantity']) fillForm.elements[key].value = '';
    message('fill-message', fill.origin === 'EXISTING' ? 'Existing holding added to the portfolio.' : 'Confirmed Kite fill recorded.');
  });

  fillForm.elements.fill_date.value = indiaDate;
  fillForm.elements.fill_date.max = indiaDate;
  for (const mode of fillForm.elements.origin) {
    mode.addEventListener('change', () => {
      fillForm.elements.trade_id.value = '';
      if (dashboard) refreshFillForm('');
    });
  }
  fillForm.elements.fill_price.addEventListener('input', () => dashboard && previewTarget());
  fillForm.elements.symbol.addEventListener('change', () => dashboard && previewTarget());
  for (const control of ['side', 'slot_id']) {
    fillForm.elements[control].addEventListener('change', () => refreshFillForm());
  }
  byId('favourite-form').addEventListener('submit', async event => {
    event.preventDefault();
    const button = event.currentTarget.querySelector('button');
    button.disabled = true;
    await setFavourite(byId('favourite-symbol').value, true);
    button.disabled = byId('favourite-symbol').disabled;
  });

  try {
    const [data, demo] = await Promise.all([api('/api/dashboard'), api('/api/demo')]);
    render(data);
    byId('demo-lots').replaceChildren(...demo.lots.map(lot => element('span', money(lot.fill_price))));
    byId('demo-target').textContent = money(demo.sell_all_target);
    byId('demo-formula').textContent = money(demo.highest_fill_price) + ' highest fill × 1.06';
  } catch (error) {
    message('upload-message', 'Could not load the dashboard. ' + error.message, true);
  }
} else {
  for (const id of ['etf-search', 'etf-filter', 'favourites-filter']) {
    byId(id).addEventListener('input', () => {
      if (dashboard) renderUniverse(dashboard);
    });
  }
  try {
    render(await api('/api/dashboard'));
  } catch (error) {
    byId('universe-count').textContent = error.message;
  }
}

setInterval(async () => {
  refreshDueCountdowns();
  const version = refreshVersion;
  try {
    const updated = await api('/api/dashboard');
    if (version === refreshVersion && JSON.stringify(updated) !== JSON.stringify(dashboard)) {
      render(updated);
    }
  } catch {
    // A local server restart can briefly interrupt refresh. The next poll retries.
  }
}, 15_000);
