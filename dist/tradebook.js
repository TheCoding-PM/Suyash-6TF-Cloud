{
  const form = document.getElementById('tradebook-upload');
  const file = document.getElementById('tradebook-file');
  const status = document.getElementById('tradebook-status');
  const body = document.getElementById('tradebook-rows');
  const decimals = new Intl.NumberFormat('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const fields = ['trade_date', 'symbol', 'trade_type', 'quantity', 'price', 'exchange', 'order_id', 'trade_id'];

  async function refresh(payload) {
    const response = await fetch('/api/tradebook', payload ? {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload),
    } : {});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Tradebook request failed.');
    body.replaceChildren(...data.trades.map(trade => {
      const row = document.createElement('tr');
      for (const field of fields) {
        const cell = row.insertCell();
        cell.textContent = field === 'quantity' || field === 'price' ? decimals.format(trade[field]) : trade[field];
      }
      return row;
    }));
    if (!data.trades.length) {
      const cell = body.insertRow().insertCell();
      cell.colSpan = fields.length;
      cell.textContent = 'No Tradebook fills uploaded yet.';
    }
    if (payload) {
      let message = data.added + ' added · ' + data.duplicates + ' duplicates skipped';
      if (data.conflicts.length) {
        const details = data.conflicts.slice(0, 5).map(row => row.symbol + ' ' + row.date + ' #' + row.trade_id);
        message += ' · ' + data.conflicts.length + ' conflicts kept unchanged (' + details.join(', ')
          + (data.conflicts.length > details.length ? ', …)' : ')');
      }
      status.textContent = message;
      status.classList.toggle('error', data.conflicts.length > 0);
    }
  }

  const showError = error => {
    status.textContent = error.message;
    status.classList.add('error');
  };

  const submit = form.querySelector('button');
  submit.disabled = true;
  form.addEventListener('submit', async event => {
    event.preventDefault();
    submit.disabled = true;
    status.classList.remove('error');
    status.textContent = 'Importing trades…';
    try {
      await refresh({csv: await file.files[0].text()});
      form.reset();
    } catch (error) {
      showError(error);
    } finally {
      submit.disabled = false;
    }
  });
  refresh().catch(showError).finally(() => { submit.disabled = false; });
}
