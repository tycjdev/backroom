# Automation and the API

## Routing rules

**Admin › Automation › Routing rules** decides where new tickets go before anyone looks at them. Rules run once, on every new ticket from the portal, email, IT or the API, before its SLA clock starts. So a rule that raises the priority also tightens the targets.

A rule is conditions and actions:

- **When** the title or description mentions any of some words, or the type, priority, category, channel, requester, requester's department, affected item type or catalogue item is (or isn't) something. Match all the conditions, or any one.
- **Then** put it in a group, give it to someone, set the category, raise the priority, notify someone, or add an internal note for the agent.

Three behaviours keep rules from surprising people:

1. Rules only fill in what's blank. If an agent logs a ticket and picks a group, no rule moves it.
2. A priority rule only ever raises the priority. It never lowers what the requester's impact and urgency gave it.
3. Rules run top to bottom. Tick **Stop here** on a rule to skip the rest when it matches.

Each ticket shows which rules routed it, so agents can see why it landed with them.

## Webhooks

**Admin › Automation › Webhooks** posts to another system when something happens:

| Event | When |
| --- | --- |
| `ticket.created`, `ticket.assigned`, `ticket.resolved` | A ticket is raised, given to someone, or resolved |
| `ticket.sla_breached` | A ticket goes past its resolve target |
| `problem.created`, `problem.resolved` | A problem is opened or resolved |
| `change.submitted`, `change.approved`, `change.rejected` | A change goes for approval, or is decided |
| `change.completed`, `change.failed` | A change is finished |

Pick **A chat message** to post a one-line summary with a link to Slack, Microsoft Teams or Google Chat incoming webhooks. Pick **Signed JSON** for your own systems:

```http
POST /your/endpoint HTTP/1.1
Content-Type: application/json
Backroom-Event: ticket.created
Backroom-Signature: t=1767225600,v1=5f2b…

{"event":"ticket.created","occurred_at":"2027-01-01T08:00:00+00:00",
 "data":{"ref":"INC-1042","number":1042,"title":"Wi-Fi drops in the Taal room","type":"incident",
         "status":"new","priority":"p3","group":"Network","assignee":null,"requester":"Paolo Mendoza",
         "url":"https://itsm.example.com/desk/1042"}}
```

Deliveries go through the job queue, so a slow receiver never slows the desk. Anything other than a 2xx answer is retried with a growing delay, up to five tries. The webhook list shows the last result and how many failed. **Send a test** posts a `ping` event straight away.

### Checking the signature

Each webhook has a secret, shown once when you create it. **New secret** replaces it. To check a request, work out HMAC-SHA256 of the timestamp, a full stop and the raw body, keyed with the secret, and compare it with `v1`. Reject requests whose timestamp is more than five minutes old, so a captured request can't be replayed.

```python
import hashlib, hmac, time

def verify(secret: str, header: str, body: bytes, tolerance: int = 300) -> bool:
    parts = dict(p.split("=", 1) for p in header.split(","))
    if abs(time.time() - int(parts["t"])) > tolerance:
        return False
    expected = hmac.new(secret.encode(), parts["t"].encode() + b"." + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts["v1"])
```

```js
import crypto from "node:crypto";

export function verify(secret, header, rawBody, tolerance = 300) {
  const parts = Object.fromEntries(header.split(",").map((p) => p.split("=", 2)));
  if (Math.abs(Date.now() / 1000 - Number(parts.t)) > tolerance) return false;
  const expected = crypto.createHmac("sha256", secret).update(`${parts.t}.`).update(rawBody).digest("hex");
  return crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(parts.v1));
}
```

## The API

Everything the web app does goes through the same API, so anything you can click you can script. Browse it at `/docs` on your Backroom, with every endpoint, field and error. The machine-readable description is at `/api/v1/openapi.json`.

Make a key in **Admin › API keys**. It acts as you, with your role, and is shown once. Send it as a bearer token:

```sh
curl -H "Authorization: Bearer bkr_..." https://itsm.example.com/api/v1/tickets?view=open
```

```sh
curl -X POST -H "Authorization: Bearer bkr_..." -H "Content-Type: application/json" \
  -d '{"title": "Backup job failed on SRV-FILE-01", "impact": 2, "urgency": 2}' \
  https://itsm.example.com/api/v1/tickets
```

Errors follow RFC 9457: a JSON body with `title`, `status`, a stable `code` you can test against, and `errors` listing each field that was wrong. Lists are paginated with a `cursor` and a `limit` of up to 200. Every change made with a key is recorded in the audit log, marked as made through the API.
