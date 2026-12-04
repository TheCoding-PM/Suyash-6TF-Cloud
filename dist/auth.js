const statusMessage = document.getElementById('auth-status');

async function request(path, data) {
  const response = await fetch(path, data ? {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data),
  } : {});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Request failed.');
  return result;
}

function status(text, error = false) {
  statusMessage.textContent = text;
  statusMessage.classList.toggle('error', error);
}

function action(id, task) {
  const form = document.getElementById(id);
  if (!form) return;
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('button');
    button.disabled = true;
    try {
      await task(Object.fromEntries(new FormData(form)));
      form.reset();
    } catch (error) {
      status(error.message, true);
    } finally {
      button.disabled = false;
    }
  });
}

action('sign-in', async data => {
  const user = await request('/api/login', data);
  location.assign(user.temporary ? '/account' : user.role === 'admin' ? '/' : '/universe');
});
action('password-form', async data => {
  const user = await request('/api/password', data);
  location.assign(user.role === 'admin' ? '/' : '/universe');
});

const identity = document.getElementById('identity');
if (identity) {
  request('/api/account').then(user => {
    identity.textContent = user.temporary ? 'Set your own password to continue.' : 'Signed in as ' + user.name;
  }).catch(error => status(error.message, true));
  document.getElementById('logout').addEventListener('click', async () => {
    try {
      await request('/api/logout', {});
      location.assign('/login');
    } catch (error) {
      status(error.message, true);
    }
  });
}

const userList = document.getElementById('user-list');
function renderUsers(users) {
  userList.replaceChildren(...users.map(user => {
    const row = document.createElement('div');
    row.className = 'user-row';
    const details = document.createElement('span');
    details.textContent = user.name + (user.role === 'admin' ? ' · Administrator' :
      user.temporary ? ' · Awaiting first sign-in' : ' · Member');
    row.append(details);
    if (user.role === 'member') {
      const button = document.createElement('button');
      button.className = 'secondary-button';
      button.textContent = 'Remove';
      button.addEventListener('click', async () => {
        if (!confirm('Remove access for ' + user.name + '?')) return;
        button.disabled = true;
        try {
          renderUsers((await request('/api/users', {action: 'remove', name: user.name})).users);
          status('User removed.');
        } catch (error) {
          status(error.message, true);
          button.disabled = false;
        }
      });
      row.append(button);
    }
    return row;
  }));
}
if (userList) {
  request('/api/users').then(data => renderUsers(data.users)).catch(error => status(error.message, true));
  action('add-user', async data => {
    renderUsers((await request('/api/users', {...data, action: 'create'})).users);
    status('User added. Share their temporary password privately.');
  });
}
