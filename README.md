# Suyash 6TF Trading Desk

The authenticated dashboard runs on Python 3.9+ and keeps its account database, imported prices, and portfolio ledger in the configured state directory. The administrator can invite or remove read-only members. Members can view market signals, while the administrator alone can manage uploads, lag pairs and the portfolio.

## Local setup

Create one administrator. The prompt asks for a temporary password without echoing it.

```sh
python3 -B serve.py --create-admin admin
./run-authenticated.sh
```

Open http://127.0.0.1:8766/login and choose a new password on the first sign-in. Add members from **Manage users**. Share temporary passwords privately.

## Cloudflare

Use a named Cloudflare Tunnel to forward the dashboard hostname to `http://127.0.0.1:8766`. Start the authenticated origin with its exact public HTTPS address so it validates requests and sets secure cookies.

```sh
./run-authenticated.sh --origin https://etf.example.com
```

The machine running the app and tunnel must stay online. Keep the state directory private and back it up separately. The dashboard's HTTP server and local database need a persistent host. Cloudflare's static Pages hosting does not run this backend.

The original dashboard module and LaunchAgent installer are for private loopback use. Use `serve.py` for a Cloudflare route.

## Checks

```sh
python3 -B -m unittest
```

## Render with Neon

This deployment runs the authenticated Python service on Render Free and saves all mutable data to Neon Postgres over TLS. The Blueprint in `render.yaml` configures the service. Use a dedicated Neon database and keep its connection string in Render's secret `DATABASE_URL` environment variable.

Before deploying, install `requirements.txt` and run `python3 -B migrate_to_neon.py` from a trusted terminal. The migration reads the local state and accounts, refuses a destination containing different data, and verifies that the stored rows match the source. Dashboard history, configuration, audit history, ledger fills, and account password verifiers are copied. Active login sessions are left behind, so users sign in again. Keep the local files as a backup and stop editing the local dashboard while switching to the hosted service.
