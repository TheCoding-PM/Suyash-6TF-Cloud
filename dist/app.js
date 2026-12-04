const byId = id => document.getElementById(id);
const uploadForm = byId('upload');
const currency = new Intl.NumberFormat('en-IN', {
  style: 'currency', currency: 'INR', minimumFractionDigits: 2, maximumFractionDigits: 2,
});
const money = value => value == null ? '—' : currency.format(value);
const decimals = new Intl.NumberFormat('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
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

const universeFilters = ['etf-search', 'etf-filter', 'favourites-filter', 'nav-filter'];
const universePageSize = 50;
let universePage = 0;

function renderUniverse(data) {
  const query = byId('etf-search').value.trim().toUpperCase();
  const status = byId('etf-filter').value;
  byId('favourites-filter').closest('label').hidden = Boolean(data.read_only);
  byId('sync-nav').hidden = Boolean(data.read_only);
  document.querySelectorAll('[data-admin-only]').forEach(node => { node.hidden = Boolean(data.read_only); });
  const favouritesFilter = data.read_only ? '' : byId('favourites-filter').value;
  const navStatus = byId('nav-filter').value;
  const favourites = new Set(data.favourites);
  const entries = Object.entries(data.signals).sort(([left], [right]) => left.localeCompare(right));
  const matches = entries.filter(([symbol, signal]) => (!status || signal.signal === status)
    && (!favouritesFilter || favourites.has(symbol) === (favouritesFilter === 'yes'))
    && (!navStatus || (data.nav?.[symbol]?.status ?? 'missing') === navStatus)
    && (symbol + ' ' + data.etf_names[symbol]).toUpperCase().includes(query));
  byId('universe-count').textContent = matches.length + ' of ' + entries.length + ' ETFs · ' + data.session;
  byId('nav-status').textContent = Object.keys(data.nav).length + ' of ' + entries.length + ' ETFs with saved NAV'
    + (data.nav_sync ? ' · last synced ' + timestamp(data.nav_sync.at) : '');
  const pageCount = Math.ceil(matches.length / universePageSize);
  universePage = Math.min(universePage, Math.max(0, pageCount - 1));
  const offset = universePage * universePageSize;
  const page = matches.slice(offset, offset + universePageSize);
  byId('universe-page').textContent = matches.length
    ? (offset + 1) + '–' + (offset + page.length) + ' of ' + matches.length + ' ETFs' : 'No matching ETFs';
  byId('universe-prev').disabled = universePage === 0;
  byId('universe-next').disabled = universePage + 1 >= pageCount;
  byId('clear-etf-filters').disabled = !universeFilters.some(id => byId(id).value);
  table('universe-rows', page.map(([symbol, signal]) => {
    const cells = signalCells(symbol, signal);
    const name = element('div', data.etf_names[symbol], 'etf-name');
    const title = element('div', '');
    title.append(cells[0], name);
    cells[0] = title;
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
    const nav = data.nav[symbol];
    const gap = nav?.premium_pct == null ? '—' : decimals.format(nav.premium_pct) + '%';
    return [data.read_only ? '—' : heart, ...cells, signal.history_sessions, money(nav?.nav), nav?.date ?? '—',
      money(nav?.close), nav?.status ?? '—', money(nav?.difference), gap];
  }), 'No ETFs match these filters.', 14);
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
  renderBuySignals(data);
}

function buySymbols(data, sort) {
  if (sort !== 'nav') return data.next_session_buy_signals;
  const score = symbol => {
    const value = data.nav?.[symbol]?.premium_pct;
    return value == null ? Infinity : Number(value);
  };
  return [...data.next_session_buy_signals].sort((left, right) => score(left) - score(right));
}

function buyNavCell(nav, session) {
  if (nav?.premium_pct == null) return '—';
  const value = Number(nav.premium_pct);
  const signed = value > 0 ? '+' : '';
  const tone = value < 0 ? 'buy' : value > 0 ? 'pending' : 'muted';
  const cell = element('div', '');
  cell.append(badge(signed + decimals.format(value) + '% · ' + nav.status, tone),
    element('small', nav.date + (nav.date === session ? '' : ' · Earlier session')));
  return cell;
}

const buyPageSize = 5;
let buyVisible = buyPageSize;
let buySession;

function renderBuySignals(data) {
  if (buySession !== data.session) {
    buySession = data.session;
    buyVisible = buyPageSize;
  }
  byId('passing-detail').textContent = 'For ' + (data.next_buy_session || 'the next session') + ' · based on the ' + data.session + ' close';
  const symbols = buySymbols(data, byId('buy-sort').value);
  const canonicalRank = new Map(data.next_session_buy_signals.map((symbol, index) => [symbol, index + 1]));
  const visible = symbols.slice(0, buyVisible);
  table('passing-rows', visible.map(symbol => {
    const estimate = data.buy_estimates?.[symbol];
    return [canonicalRank.get(symbol), ...signalCells(symbol, data.signals[symbol]),
      buyNavCell(data.nav?.[symbol], data.session), money(estimate?.indicative_target), timingCell(estimate?.timing_estimate)];
  }), data.awaiting_session ? 'Awaiting final Bhavcopy.' : 'No qualified pair triggered a BUY for this session.', 10);
  byId('buy-pagination').hidden = !symbols.length;
  byId('buy-page-count').textContent = 'Showing ' + visible.length + ' of ' + symbols.length + ' BUYs';
  byId('buy-more').disabled = visible.length >= symbols.length;
}

function renderExit(data) {
  const portfolio = data.portfolio_summary;
  const messages = ['Latest saved session ' + portfolio.session];
  if (portfolio.missing.length) messages.push('No saved close for ' + portfolio.missing.join(', '));
  if (portfolio.stale.length) messages.push('Earlier closes for ' + portfolio.stale.join(', '));
  if (portfolio.unmatched.length) messages.push('Missing purchase history for ' + portfolio.unmatched.join(', '));
  byId('exit-status').textContent = messages.join(' · ');
  table('exit-holdings', portfolio.holdings.map(holding => [
    element('strong', holding.symbol), decimals.format(holding.quantity), money(holding.average_cost),
    money(holding.close), holding.close_date ?? '—', money(holding.market_value), money(holding.unrealized),
  ]), 'Upload a Tradebook CSV or add fills in the ledger to see your open holdings.', 7);
  table('position-rows', Object.entries(data.positions).map(([symbol, position]) => [
    element('strong', symbol), position.open_lots, decimals.format(position.quantity), money(position.highest_fill_price),
    targetCell(position.sell_all_target), money(position.session_high), badge(...targetLabels[position.target_status]),
    timingCell(position.timing_estimate),
  ]), 'No legacy lots with a sell-all target. Tradebook holdings are shown above.', 8);
  refreshDueCountdowns();
}

function render(data) {
  dashboard = data;
  if (byId('exit-holdings')) {
    renderExit(data);
    return;
  }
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
  const portfolio = data.portfolio_summary;
  byId('overview-value').textContent = money(portfolio.market_value);
  byId('overview-invested').textContent = money(portfolio.invested) + ' invested · ' + portfolio.session
    + (portfolio.missing.length || portfolio.unmatched.length ? ' · partial data' : '');
  renderSignals(data);
  byId('tradebook-buy-value').textContent = money(data.tradebook_buy_value);
  byId('fill-count').textContent = '(' + data.fill_history.length + ')';
  table('fill-rows', data.fill_history.map(fill => [
    fill.fill_date, fill.trade_id, badge(fill.side, fill.side === 'BUY' ? 'buy' : 'sell'),
    fill.symbol, money(fill.fill_price), decimals.format(fill.quantity), money(fill.trade_value),
    fill.origin === 'TRADEBOOK' ? 'Zerodha CSV' : fill.origin === 'EXISTING' ? 'Existing holding' : 'Kite fill',
  ]), 'No holdings or fills recorded.', 8);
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
    }
  });
}

if (uploadForm) {
  const bhavcopyInput = byId('bhavcopy');
  byId('buy-sort').addEventListener('change', () => {
    buyVisible = buyPageSize;
    if (dashboard) renderBuySignals(dashboard);
  });
  byId('buy-more').addEventListener('click', () => {
    if (!dashboard) return;
    buyVisible += buyPageSize;
    renderBuySignals(dashboard);
  });
  handleSubmit(uploadForm, 'upload-message', async () => {
    const files = [...bhavcopyInput.files];
    const session = uploadForm.elements.session.value;
    render(await api('/api/bhavcopy', {session, files: await Promise.all(files.map(filePayload))}));
    bhavcopyInput.value = '';
    message('upload-message', 'Imported ' + files.length + (files.length === 1 ? ' file.' : ' files.'));
  });

  byId('favourite-form').addEventListener('submit', async event => {
    event.preventDefault();
    const button = event.currentTarget.querySelector('button');
    button.disabled = true;
    await setFavourite(byId('favourite-symbol').value, true);
    button.disabled = byId('favourite-symbol').disabled;
  });

  try {
    render(await api('/api/dashboard'));
  } catch (error) {
    message('upload-message', 'Could not load the dashboard. ' + error.message, true);
  }
} else if (byId('exit-holdings')) {
  try {
    const [data, demo] = await Promise.all([api('/api/dashboard'), api('/api/demo')]);
    render(data);
    byId('demo-lots').replaceChildren(...demo.lots.map(lot => element('span', money(lot.fill_price))));
    byId('demo-target').textContent = money(demo.sell_all_target);
    byId('demo-formula').textContent = money(demo.highest_fill_price) + ' highest fill × 1.06';
  } catch (error) {
    byId('exit-status').textContent = error.message;
  }
} else {
  byId('sync-nav').addEventListener('click', async event => {
    const button = event.currentTarget;
    button.disabled = true;
    byId('nav-status').textContent = 'Downloading NAVs…';
    try {
      await api('/api/nav-sync', {});
      render(await api('/api/dashboard'));
    } catch (error) {
      byId('nav-status').textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  function applyUniverseFilters() {
    universePage = 0;
    if (dashboard) renderUniverse(dashboard);
  }
  for (const id of universeFilters) byId(id).addEventListener('input', applyUniverseFilters);
  byId('clear-etf-filters').addEventListener('click', () => {
    for (const id of universeFilters) byId(id).value = '';
    applyUniverseFilters();
    byId('etf-search').focus();
  });
  for (const [id, direction] of [['universe-prev', -1], ['universe-next', 1]]) {
    byId(id).addEventListener('click', () => {
      if (!dashboard) return;
      universePage += direction;
      renderUniverse(dashboard);
      if (byId(id).disabled) byId(direction > 0 ? 'universe-prev' : 'universe-next').focus();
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
