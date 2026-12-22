# Installing Backroom

## What you need

- A Linux machine or VM with Docker and the Compose plugin. Two CPU cores and 2 GB of memory is plenty for a few hundred people.
- A name for it on your network, such as `itsm.example.com`, and a TLS certificate for that name.
- An SMTP account for outgoing mail, if you want Backroom to email people. An IMAP mailbox, if you want email to become tickets.

## 1. Get it running

```sh
git clone https://github.com/tycjdev/backroom.git && cd backroom
cp .env.example .env
```

Edit `.env`. Two settings matter on day one:

| Setting | Set it to |
| --- | --- |
| `BACKROOM_DB_PASSWORD` | A long random value. `openssl rand -base64 32` makes one. |
| `BACKROOM_BASE_URL` | The address people will type, such as `https://itsm.example.com`. Links in emails use it, and sign-in cookies are only sent over HTTPS when it starts with `https://`. |

Then start it:

```sh
docker compose up -d --build
docker compose ps        # web and worker should say "healthy" within a minute
```

The web service applies any database changes before it starts, so there's no separate migration step.

## 2. Put it behind HTTPS

Backroom listens on port 8080 over plain HTTP. Put a reverse proxy in front of it that handles TLS. Out of the box the port only answers on the machine it runs on, so the proxy is the only way in. Two examples:

**Caddy** fetches and renews a certificate by itself:

```
itsm.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

**nginx**:

```nginx
server {
    listen 443 ssl http2;
    server_name itsm.example.com;
    ssl_certificate     /etc/ssl/itsm.example.com.crt;
    ssl_certificate_key /etc/ssl/itsm.example.com.key;
    client_max_body_size 12m;   # attachments are capped at 10 MB

    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

**When the proxy runs on another machine**, set two things in `.env`:

- `BACKROOM_BIND=0.0.0.0` opens the port to the network. Firewall it so only the proxy can reach it.
- `BACKROOM_TRUSTED_PROXIES` is the proxy's address. Backroom believes the visitor address in `X-Forwarded-For` only when it comes from here, and uses it to limit sign-in attempts. Never set it to `*`, or visitors can pretend to be anyone.

## 3. Create the first admin

Open your address. The first visit asks for your organisation's name, time zone and currency, and creates the first admin. After that, the setup page is gone for good.

From there:

1. **People**: add your IT team and give them the Agent role. Employees can be added here too, and anyone who emails the service desk gets an account the first time they write.
2. **Groups**: make one for each team that takes tickets, such as Service Desk and Network.
3. **Desk settings**: check the business hours, holidays and SLA targets. Sensible defaults are already there.
4. **Request catalogue**: add the things people ask for most, with a short form for each.

## 4. Email

Outgoing mail sends ticket updates to requesters and notifications to IT. Without it, Backroom keeps every email in **Admin › Email outbox** so you can see what it would have sent.

```ini
BACKROOM_SMTP_HOST=smtp.example.com
BACKROOM_SMTP_PORT=587
BACKROOM_SMTP_USER=servicedesk@example.com
BACKROOM_SMTP_PASSWORD=...
BACKROOM_SMTP_FROM=servicedesk@example.com
```

Incoming mail turns new messages into tickets and replies into comments on the right ticket. The worker checks the mailbox every minute. Use a mailbox only Backroom reads, because it marks messages as read.

```ini
BACKROOM_IMAP_HOST=imap.example.com
BACKROOM_IMAP_USER=servicedesk@example.com
BACKROOM_IMAP_PASSWORD=...
```

### Replies from IT staff by email

Anyone can put any address in the From line of an email. So Backroom only sends a staff reply on to the requester when your mail server vouches for the sender. Your server writes its verdict in a header called `Authentication-Results`. Open a received email's source, find that header, and copy the name it starts with:

```
BACKROOM_IMAP_AUTHSERV_ID=mx.google.com
```

Some servers, such as Microsoft 365, leave the name out. Set `*` for those, which believes the top header whoever wrote it. Only do that if your server always adds one of its own. Your domain also needs a DMARC record.

Until this is set, or when a check fails, a staff reply by email is kept as an internal note marked as unverified. Employees replying to their own tickets aren't affected.

Out-of-office replies and bounces are ignored. Alerts and mailing-list mail still become tickets, but get no "We've got it" email back, and one address gets at most five of those an hour. That stops two mailboxes from answering each other for ever.

Restart after changing `.env`: `docker compose up -d`.

## If you forget your password

An admin can set a new password for anyone under **People**. If you are the only admin, set it from the server:

```
docker compose exec web python -m backroom.reset_password you@example.com
```

## Everything else in `.env`

| Setting | What it does |
| --- | --- |
| `BACKROOM_PORT` | The port on the host. Default 8080. |
| `BACKROOM_SENTRY_DSN` | Sends errors to Sentry, if you use it. |
| `BACKROOM_LOG_LEVEL`, `BACKROOM_LOG_JSON` | Logs go to standard output as JSON lines. `docker compose logs -f web` shows them. |
| `BACKROOM_DEMO_MODE` | Shows a "Demo data" badge. Only for the demo company. |

## Security notes

- Passwords are hashed with Argon2. Sign-ins lock for 15 minutes after 10 failures for one account from one address, 50 for one account from anywhere, or 100 from one address.
- Sessions use an HttpOnly cookie with a CSRF check on every change. API keys are stored hashed and shown once.
- Every change to records is written to the audit log, which auditors can read but nobody can edit.
- Attachments are served with a strict content policy, and only images, PDFs and plain text open in the browser. Everything else downloads.
