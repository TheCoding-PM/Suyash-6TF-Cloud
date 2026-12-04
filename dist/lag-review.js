const form = document.getElementById('review-form');
const message = document.getElementById('status');
const activate = document.getElementById('activate');
let draft;
let busy = false;
async function request(value) {
  const response = await fetch('/api/lag-review', value ? {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(value)
  } : {});
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || 'Could not load the lag review.');
  document.getElementById('active').textContent =
    payload.active_pairs + ' voting pairs across ' + payload.active_etfs + ' ETFs are active.';
  draft = payload.draft;
  document.getElementById('review-result').hidden = !draft;
  if (draft) {
    document.getElementById('period').textContent =
      draft.summary.filter(row => row.entries > 0).length + ' of ' + draft.summary.length
      + ' ETFs evaluated · entries from ' + draft.entry_start + ' to before ' + draft.entry_stop
      + ' · latest prices ' + draft.cutoff + ' · historical, same-sample comparison';
    document.getElementById('period').textContent += ' · Warmup starts ' + draft.warmup_start + ' · Review date ' + draft.as_of;
    const results = document.getElementById('results');
    results.replaceChildren(...draft.summary.map(row => {
      const tr = document.createElement('tr');
      const precis = (hits, misses) => (hits + misses ? (100 * hits / (hits + misses)).toFixed(2) + '%' : '—');
      for (const value of [row.symbol, row.entries || 'No eligible entries', row.cutoff || '—', row.old + ' → ' + row.new,
        ...['baseline', 'active', 'candidate'].map(key =>
          row.entries ? row[key + '_hits'] + ' / ' + row[key + '_false'] + ' · ' +
          precis(row[key + '_hits'], row[key + '_false']) : '—'),
      ]) {
        const td = document.createElement('td'); td.textContent = value; tr.append(td);
      }
      const pairs = draft.pairs[row.symbol] || [];
      if (pairs.length) {
        const review = document.createElement('details');
        const title = document.createElement('summary');
        title.textContent = 'See ' + pairs.length + ' pairs';
        const list = document.createElement('p');
        list.textContent = pairs.map(([a,b,h,f]) => '(' + a + ', ' + b + ') ' + h + '/' + (h+f) + ' hits · ' + precis(h,f)).join('  |  ');
        review.append(title, list);
        tr.cells[3].append(review);
      }
      return tr;
    }));
  }
}
async function action(value, success) {
  if (busy) return;
  busy = true;
  form.querySelector('button').disabled = activate.disabled = true;
  message.classList.remove('error');
  message.textContent = value.action === 'generate' ? 'Evaluating lag pairs…' : 'Activating reviewed pairs…';
  try { await request(value); message.textContent = success; }
  catch (error) { message.classList.add('error'); message.textContent = error.message; }
  finally { busy = false; form.querySelector('button').disabled = activate.disabled = false; }
}
form.addEventListener('submit', event => {
  event.preventDefault();
  action({action: 'generate'}, 'Preview ready. Daily voting pairs have not changed.');
});
activate.addEventListener('click', () => {
  if (draft && window.confirm('Activate these pairs for the daily dashboard?')) {
    action({action: 'activate', draft_id: draft.id}, 'Reviewed pairs are now active.');
  }
});
request().catch(error => { message.textContent = error.message; });
