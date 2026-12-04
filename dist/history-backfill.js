const form = document.getElementById('backfill-form');
const message = document.getElementById('backfill-message');
let busy = false;
let lastSignature;

async function refresh(files) {
  const response = await fetch('/api/history-backfill', files ? {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({files})
  } : {});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Backfill unavailable');
  if (files) {
    message.textContent = result.receipts.map(r =>
      r.error ? r.file + ': ' + r.error
        : r.symbol + ': ' + (r.status === 'Imported'
          ? r.added + ' added, ' + r.conflicts + ' conflicts skipped' : r.status)).join(' · ');
  }
  const signature = JSON.stringify(result.rows);
  if (signature === lastSignature) return;
  lastSignature = signature;
  document.getElementById('ranking-note').textContent =
    'Ranked ETFs use traded value from Bhavcopies dated ' + result.ranking_sessions.join(', ');
  document.getElementById('window').textContent = 'One-year coverage check: ' + result.start + ' through ' + result.end;
  for (const [id, value] of [['covered', 'Year range covered'], ['partial', 'Partial'], ['missing', 'Missing']]) {
    document.getElementById(id).textContent = result.rows.filter(row => row.coverage === value).length;
  }
  const body = document.getElementById('backfill-rows');
  body.replaceChildren(...result.rows.map(row => {
    const tr = document.createElement('tr');
    const attempt = row.last_import;
    for (const val of [row.rank, row.symbol, row.turnover == null ? null : Number(row.turnover).toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2}),
      row.bars, row.first, row.latest, row.coverage, attempt.error || (attempt.status && (attempt.status + ' · ' + (attempt.added || 0) + ' added'))]) {
      const td = document.createElement('td'); td.textContent = val ?? '—'; tr.append(td);
    }
    return tr;
  }));
}
form.addEventListener('submit', async event => {
  event.preventDefault();
  if (busy) return;
  busy = true;
  form.querySelector('button').disabled = true;
  message.textContent = 'Importing…';
  try {
    const files = await Promise.all([...document.getElementById('history-files').files].map(async file => ({name: file.name, data: await file.text()})));
    await refresh(files);
    form.reset();
  } catch (error) { message.textContent = error.message; }
  finally { busy = false; form.querySelector('button').disabled = false; }
});
refresh().catch(error => { message.textContent = error.message; });
setInterval(() => { if (!busy) refresh().catch(() => {}); }, 5000);
