# Task: receive Upkip client requests in Upkeep-email-sys

You are working in the GitHub repository `MrPlenty8/Upkeep-email-sys` (the Outreach app in `outreach-ai/`). Make it receive requests that clients send through the Upkip website and show them to the team on a new **Requests** page.

This was checked against commit `a69e2b5`. The code in sections 4 and 5 was run against that commit: the 34 existing tests and 5 new ones passed. If `main` has moved on, fit the changes to the current code.

## 1. How it fits together

```
Landing page  ->  Upkip request form  ->  Upkip backend  ->  POST /intake/requests  ->  Requests page
(website)         (details and files)     (keeps the          (this task)               (this task)
                                           original)
```

- **Upkip keeps the original** request, its files, and the quote, order and invoice that follow. Outreach holds a copy so the team sees it and can reply.
- **Only Upkip's server calls Outreach.** The visitor's browser never does, so no secret ever goes in a web page and no CORS is needed.
- **Upkip already sends the client a confirmation.** Outreach must not send one too.

| Part | Who builds it |
|---|---|
| Receiving endpoint, storage, Requests page, tests | You, in this repository |
| Sending each request, retrying, and the "deleted" message | Built in `MrPlenty8/Upkip`: `backend/app/services/outreach.py` |
| The shared secret, merging, and going live | The owner |

## 2. Rules

1. **Work on a branch and open a pull request. Do not push to or merge into `main`.** A push to `main` that passes its tests goes live on the VPS by itself within minutes.
2. **Never add a requester to `contacts`, a campaign or a draft.** Asking for a quote is not permission for marketing. Show `consent.marketing`, but do not act on it.
3. Do not send any email automatically, and do not pass request data to the AI provider.
4. Do not weaken the login, Origin, session or CSRF checks on any other route. Only the new endpoint skips them, because it has its own signature check.
5. Never commit or log the secret, and do not log request contents.
6. Treat every value as untrusted text. Use the page's `el()` helper or `textContent`, never `innerHTML`.
7. Database changes must only add things. A failed release goes back to the previous code but keeps the database.
8. Keep `/version`, `/login` and the 401 from `/api/state` as they are. The release health check depends on them.

## 3. The contract

Both sides must follow this exactly. If you need to change it, tell the owner so the Upkip side changes too.

`POST https://outreach.2-25-240-90.sslip.io/intake/requests`

| Header | Value |
|---|---|
| `Content-Type` | `application/json` |
| `X-Upkip-Timestamp` | Current Unix time in whole seconds |
| `X-Upkip-Signature` | Lowercase hex HMAC-SHA256 of `timestamp + "." + raw body`, keyed with `INTAKE_SECRET` |

Check the signature against the raw bytes before parsing the JSON. Refuse timestamps more than 300 seconds off. The timestamp and signature are made fresh on every retry.

Signature example, to confirm both sides agree:

```
secret     test-only-secret-0123456789abcdef-0123
timestamp  1798718400
body       {"type":"ping"}
signature  f3322c55da44cdc4678305c7a8728675927a056436671ef2d7ca991871d7b73f
```

### New request

```json
{
  "type": "request.created",
  "request": {
    "id": "7b1c4a52-0d3e-4c55-9a53-5f0a6c1f2e10",
    "ref": "REQ-00042",
    "submitted_at": "2026-12-31T12:00:00Z",
    "contact": {
      "name": "Example Person",
      "company": "",
      "email": "person@example.com",
      "phone": "+243000000000",
      "preferred_channel": "whatsapp"
    },
    "consent": { "email": true, "sms": false, "whatsapp": true, "marketing": false },
    "destination": { "city": "Lubumbashi", "country": "DR Congo", "address": "" },
    "required_date": null,
    "currency": "ZAR",
    "details": "",
    "items": [
      { "description": "Cement", "quantity": "9", "unit": "each", "specifications": "" }
    ],
    "file_count": 1,
    "admin_url": "https://UPKIP-ADDRESS/ops/rfqs/7b1c4a52-0d3e-4c55-9a53-5f0a6c1f2e10"
  }
}
```

- `id` identifies the request. The same `id` can arrive more than once and must be stored only once.
- `company` can be empty, because private people order too.
- `quantity` is text, so decimals stay exact.
- Files are not sent. `file_count` says how many there are, and `admin_url` opens the request in Upkip, which needs an Upkip login.
- Ignore fields you do not know.

### Deleted request

Sent when Upkip staff ask for the copy to be removed (`python -m app.cli outreach-forget REQ-...`). Erase the copy, but remember the `id` so a late retry cannot bring it back.

```json
{ "type": "request.deleted", "request": { "id": "7b1c4a52-0d3e-4c55-9a53-5f0a6c1f2e10" } }
```

### Replies

| Status | Meaning | What Upkip does |
|---|---|---|
| 201 | Stored | Done |
| 200 | Already had it, or deleted | Done |
| 401 | Bad signature or old timestamp | Stops and alerts staff |
| 413 | Body over 256 KB | Stops and alerts staff |
| 422 | Content is not valid | Stops and alerts staff |
| 429, 5xx or no answer | Temporary problem | Tries again later, then alerts staff |
| 503 | `INTAKE_SECRET` missing or under 32 characters | Tries again later, then alerts staff |

Reply only after the request is saved.

## 4. Backend code

### New file `outreach-ai/client_requests.py`

```python
"""Client requests received from Upkip. Kept apart from marketing contacts."""
import json
import time
from urllib.parse import urlsplit

import app

HANDLING = ('new', 'contacted', 'closed')


def init():
    with app.db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS client_requests(id TEXT PRIMARY KEY,ref TEXT,
            received INTEGER NOT NULL,payload TEXT,handling TEXT NOT NULL DEFAULT 'new',
            deleted INTEGER NOT NULL DEFAULT 0)""")


def text(source, key, limit, required=False):
    value = source.get(key)
    if value is None:
        value = ''
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError(f'Invalid {key}.')
    return value.strip()


def section(source, key):
    value = source.get(key)
    if not isinstance(value, dict):
        raise ValueError(f'Invalid {key}.')
    return value


def clean(data):
    """Keep only the fields we know, so nothing unexpected is stored or shown."""
    person, place, consent = (section(data, k) for k in ('contact', 'destination', 'consent'))
    items = data.get('items')
    if not isinstance(items, list) or not 1 <= len(items) <= 100 or not all(isinstance(i, dict) for i in items):
        raise ValueError('Invalid items.')
    files = data.get('file_count', 0)
    if type(files) is not int or not 0 <= files <= 100:
        raise ValueError('Invalid file_count.')
    email = text(person, 'email', 254, True).lower()
    if not app.EMAIL.fullmatch(email):
        raise ValueError('Invalid email.')
    link = text(data, 'admin_url', 500, True)
    if urlsplit(link).scheme not in ('https', 'http'):
        raise ValueError('Invalid admin_url.')
    return {
        'ref': text(data, 'ref', 40, True), 'submitted_at': text(data, 'submitted_at', 40, True),
        'contact': {'name': text(person, 'name', 200, True), 'company': text(person, 'company', 200), 'email': email,
                    'phone': text(person, 'phone', 20), 'preferred_channel': text(person, 'preferred_channel', 20)},
        'consent': {k: consent.get(k) is True for k in ('email', 'sms', 'whatsapp', 'marketing')},
        'destination': {'city': text(place, 'city', 120, True), 'country': text(place, 'country', 80),
                        'address': text(place, 'address', 5000)},
        'required_date': text(data, 'required_date', 10), 'currency': text(data, 'currency', 3),
        'details': text(data, 'details', 5000),
        'items': [{'description': text(i, 'description', 500, True), 'quantity': text(i, 'quantity', 30, True),
                   'unit': text(i, 'unit', 40), 'specifications': text(i, 'specifications', 5000)} for i in items],
        'file_count': files, 'admin_url': link,
    }


def receive(message):
    """Returns (reply, HTTP status). Safe to call again with the same message."""
    if not isinstance(message, dict):
        raise ValueError('Expected a JSON object.')
    kind, data = message.get('type'), section(message, 'request')
    key = text(data, 'id', 64, True)
    if kind == 'request.deleted':
        with app.db() as c:  # the empty row stays, so a late copy cannot bring the person back
            c.execute("""INSERT INTO client_requests(id,received,deleted) VALUES(?,?,1)
                ON CONFLICT(id) DO UPDATE SET ref=NULL,payload=NULL,deleted=1""", (key, int(time.time())))
        return {'deleted': True}, 200
    if kind != 'request.created':
        raise ValueError('Unknown type.')
    details = clean(data)
    with app.db() as c:
        added = c.execute('INSERT OR IGNORE INTO client_requests(id,ref,received,payload) VALUES(?,?,?,?)',
                          (key, details['ref'], int(time.time()), json.dumps(details))).rowcount
    return {'accepted': True, 'duplicate': not added}, 201 if added else 200


def listing():
    with app.db() as c:
        rows = c.execute('SELECT * FROM client_requests WHERE deleted=0 ORDER BY received DESC,rowid DESC LIMIT 500').fetchall()
    return [{'id': r['id'], 'received': r['received'], 'handling': r['handling'], **json.loads(r['payload'])} for r in rows]


def set_handling(key, value):
    if value not in HANDLING:
        raise ValueError('Unknown status.')
    with app.db() as c:
        if not c.execute('UPDATE client_requests SET handling=? WHERE id=? AND deleted=0', (value, str(key))).rowcount:
            raise ValueError('Request no longer exists.')
    return {'handling': value}
```

### Changes to `outreach-ai/secure.py`

```diff
diff --git a/outreach-ai/secure.py b/outreach-ai/secure.py
index 45356cb..3a7f1ef 100644
--- a/outreach-ai/secure.py
+++ b/outreach-ai/secure.py
@@ -1,6 +1,7 @@
 """HTTPS deployment with a single trusted Traefik hop."""
 import base64
 import hashlib
+import hmac
 import io
 import json
 import os
@@ -21,6 +22,7 @@ from werkzeug.middleware.proxy_fix import ProxyFix
 from cryptography.fernet import Fernet
 
 import app
+import client_requests
 import delivery
 
 
@@ -42,6 +44,7 @@ def build():
     initial_only = os.getenv('OWNER_ONLY') != '0'
     cipher = Fernet(os.environ['FACTOR_KEY'].encode())
     app.init()
+    client_requests.init()
     with app.db() as c:
         c.executescript("""
         CREATE TABLE IF NOT EXISTS team_policy(id INTEGER PRIMARY KEY CHECK(id=1),only_owner INTEGER NOT NULL);
@@ -99,6 +102,8 @@ def build():
         g.now = int(time.time())
         g.device = request.user_agent.string[:180]
         g.email = ''
+        if request.endpoint == 'intake':
+            return  # signed by Upkip instead of a user session
         if request.method == 'POST' and (request.headers.get('Origin') != origin or not request.is_json):
             abort(403)
         if request.endpoint in ('signin','auth','version','static'):
@@ -162,6 +167,24 @@ def build():
     def version():
         return {'revision':os.getenv('OUTREACH_REVISION','development')}
 
+    @web.post('/intake/requests')
+    def intake():
+        secret = os.getenv('INTAKE_SECRET','')
+        if len(secret) < 32:
+            return {'error':'Intake is not configured.'},503
+        raw = request.get_data()
+        if len(raw) > 262_144:
+            return {'error':'Too large.'},413
+        stamp = request.headers.get('X-Upkip-Timestamp','')
+        expected = hmac.new(secret.encode(),stamp.encode()+b'.'+raw,hashlib.sha256).hexdigest()
+        fresh = stamp.isascii() and stamp.isdecimal() and len(stamp) < 12 and abs(g.now-int(stamp)) <= 300
+        if not fresh or not hmac.compare_digest(expected.encode(),request.headers.get('X-Upkip-Signature','').encode()):
+            return {'error':'Invalid signature.'},401
+        try:
+            return client_requests.receive(json.loads(raw))
+        except ValueError as exc:
+            return {'error':'Invalid JSON.' if isinstance(exc,(json.JSONDecodeError,UnicodeDecodeError)) else str(exc)},422
+
     @web.get('/login')
     def signin():
         with app.db() as c:
@@ -496,6 +519,7 @@ def build():
             checks={r['name']:dict(r) for r in c.execute('SELECT * FROM connection_checks')}
         data['configured'].update(model=config[1],vendor='OpenCode Go' if config[0]=='opencode-go' else 'DeepSeek',
                                   check=checks.get('ai'))
+        data['requests']=client_requests.listing()
         data['mailboxes']=[]
         for account in smtp_accounts():
             email=account['email']
@@ -510,7 +534,7 @@ def build():
 
     @web.post('/api/<op>')
     def action(op):
-        if g.role=='viewer' or (g.role=='staff' and op not in ('campaign','import','generate','compose')):
+        if g.role=='viewer' or (g.role=='staff' and op not in ('campaign','import','generate','compose','request-status')):
             abort(403)
         if op in ('send','approve','suppress') and not g.fresh:
             return {'error':'Sign in again before this action.'},428
@@ -522,6 +546,8 @@ def build():
                 account=account_for(payload.get('email'))
                 result=app.send(int(payload['id']),account)
                 mark(account['email'],True)
+            elif op=='request-status':
+                result=client_requests.set_handling(payload.get('id'),payload.get('handling'))
             else:
                 result=app.action(request.path,payload,active_ai() if op in ('generate','compose') else None)
                 if op=='compose':
```

What these do:

- The new endpoint still passes the host and HTTPS check, then skips the browser login checks.
- `/api/state` now includes `requests`, newest first, for every signed-in role.
- `POST /api/request-status` with `id` and `handling` (`new`, `contacted` or `closed`) works for owner, manager, admin and staff. Viewers can only read. This status stays in Outreach and is not sent back to Upkip.

### Changes that are easy to miss

- **`outreach-ai/Dockerfile`:** add `client_requests.py` to the `COPY` line that lists the Python files. Without it the live app will not start.
- **`ops/test-image`:** add `check_requests` to the list of test modules. Without it the new tests never run in GitHub Actions.

## 5. Tests

New file `outreach-ai/check_requests.py`:

```python
import hashlib
import hmac
import json
import os
import unittest
from unittest.mock import patch

import app
import check_secure

SECRET = 'test-only-secret-0123456789abcdef-0123'
EXAMPLE = {'type': 'request.created', 'request': {
    'id': '7b1c4a52-0d3e-4c55-9a53-5f0a6c1f2e10', 'ref': 'REQ-00042', 'submitted_at': '2026-12-31T12:00:00Z',
    'contact': {'name': 'Example Person', 'company': '', 'email': 'person@example.com', 'phone': '+243000000000',
                'preferred_channel': 'whatsapp'},
    'consent': {'email': True, 'sms': False, 'whatsapp': True, 'marketing': False},
    'destination': {'city': 'Lubumbashi', 'country': 'DR Congo', 'address': ''},
    'required_date': None, 'currency': 'ZAR', 'details': '',
    'items': [{'description': 'Cement', 'quantity': '9', 'unit': 'each', 'specifications': ''}],
    'file_count': 1, 'admin_url': 'https://upkip.example/ops/rfqs/7b1c4a52-0d3e-4c55-9a53-5f0a6c1f2e10'}}


class Requests(unittest.TestCase):
    post = check_secure.Security.post
    enroll = check_secure.Security.enroll

    def setUp(self):
        check_secure.Security.setUp(self)
        env = patch.dict(os.environ, INTAKE_SECRET=SECRET)
        env.start()
        self.addCleanup(env.stop)

    def deliver(self, message, secret=SECRET, age=0, tamper=b''):
        raw = json.dumps(message).encode()
        stamp = str(int(self.timer.return_value) - age)
        signature = hmac.new(secret.encode(), stamp.encode() + b'.' + raw, hashlib.sha256).hexdigest()
        return self.client.post('/intake/requests', base_url='https://example.com', data=raw + tamper,
                                headers={'Content-Type': 'application/json', 'X-Upkip-Timestamp': stamp,
                                         'X-Upkip-Signature': signature})

    def requests(self):
        return self.client.get('/api/state', base_url='https://example.com', headers=self.headers).json['requests']

    def test_received_once_and_never_a_contact(self):
        self.assertEqual(self.deliver(EXAMPLE).status_code, 201)
        again = self.deliver(EXAMPLE)
        self.assertEqual((again.status_code, again.json['duplicate']), (200, True))
        with app.db() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM contacts').fetchone()[0], 0)
        self.enroll()
        self.assertEqual([r['ref'] for r in self.requests()], ['REQ-00042'])

    def test_rejects_what_upkip_did_not_sign(self):
        for bad in (dict(secret='x' * 40), dict(age=301), dict(age=-301), dict(tamper=b' ')):
            self.assertEqual(self.deliver(EXAMPLE, **bad).status_code, 401, bad)
        with patch.dict(os.environ, INTAKE_SECRET=''):
            self.assertEqual(self.deliver(EXAMPLE, secret='').status_code, 503)

    def test_rejects_bad_content(self):
        for change in ({'admin_url': 'javascript:alert(1)'}, {'items': []}, {'contact': None}, {'ref': ''}):
            bad = {**EXAMPLE, 'request': {**EXAMPLE['request'], **change}}
            self.assertEqual(self.deliver(bad).status_code, 422, change)
        self.assertEqual(self.deliver([]).status_code, 422)

    def test_deleted_stays_deleted(self):
        self.deliver(EXAMPLE)
        gone = {'type': 'request.deleted', 'request': {'id': EXAMPLE['request']['id']}}
        self.assertEqual(self.deliver(gone).status_code, 200)
        self.deliver(EXAMPLE)
        with app.db() as c:
            self.assertEqual(tuple(c.execute('SELECT payload,deleted FROM client_requests').fetchone()), (None, 1))

    def test_handling(self):
        self.deliver(EXAMPLE)
        self.enroll()
        key = EXAMPLE['request']['id']
        self.assertEqual(self.post('api/request-status', id=key, handling='contacted').status_code, 200)
        self.assertEqual(self.requests()[0]['handling'], 'contacted')
        self.assertEqual(self.post('api/request-status', id=key, handling='other').status_code, 400)
        with app.db() as c:
            c.execute("UPDATE users SET role='viewer'")
        self.assertEqual(self.post('api/request-status', id=key, handling='closed').status_code, 403)
```

Run everything the way GitHub Actions does, from the repository root:

```sh
docker build -t outreach-ci outreach-ai
bash ops/test-image outreach-ci
```

## 6. The Requests page

Build this in `outreach-ai/workspace.html` with the existing Carbon styles and helper functions (`el`, `tag`, `button`, `empty`, `stamp`, `matches`).

**Navigation**
- Add `requests` to `tabs`, straight after `overview`, and to `titles` as "Requests".
- Add a `<section id="requests" hidden>`.
- Add an `.icon-requests` rule in `carbon/ui.css`, next to `.icon-contacts`. `email.svg` is already there to use.
- Render the list inside `refresh()` with the other sections.

**List**
- Newest first, showing the reference, name, a short summary such as "9 each Cement, to Lubumbashi", when it arrived, and its status.
- A search box for name, email, reference and item, and a status filter.
- When empty: "No requests yet. They appear here when a client sends one from the Upkip website."

**Opened request**
- Every item with quantity, unit and specifications; destination and address; date needed; currency; other details; and the number of files.
- Name, company if given, email, phone, and preferred channel. Show which channels the client agreed to.
- **Reply by email:** a `mailto:` link with the reference in the subject. Show it only if `consent.email` is true.
- **Open in Upkip:** links to `admin_url` in a new tab with `rel="noopener noreferrer"`.
- **Mark contacted**, **Close** and **Reopen** buttons, calling `api('request-status', {id, handling})` and then `refresh()`. Hide them from viewers.

**Overview**
- Add a "New requests" number that opens the Requests page, and list new requests under "Needs attention".

While the workspace is open and visible, refresh the requests about once a minute. Do not disturb someone who is typing, and **do not let this keep an idle person signed in**: today every successful call resets the 15-minute sign-out, both in the page script and in `sessions.seen`. If you cannot avoid that cleanly, leave out the automatic refresh and rely on the Refresh button.

## 7. Documentation

In `outreach-ai/README.md`, add a short section covering what the endpoint does, the `INTAKE_SECRET` setting, and the fact that requests are kept apart from marketing contacts. Mention that the encrypted backups now contain client requests, so an erased person stays in older backups until those are removed.

## 8. Finished when

- [ ] All old and new tests pass in the Docker image.
- [ ] A signed example request appears once on the Requests page, even when sent twice.
- [ ] Unsigned, altered or old messages get 401 and store nothing.
- [ ] `contacts` is unchanged after a request arrives.
- [ ] Text such as `<img src=x onerror=alert(1)>` in an item shows as plain text.
- [ ] The page works on a phone and with a keyboard.
- [ ] Campaigns, contacts, review, connections and sign-in work as before.
- [ ] The pull request is open and **not merged**, with the test results in its description.

Then report back: the pull request link, the test results, any change to section 3, and anything left undone.

## 9. For the owner: going live

Do these in order, after the Upkip side is also built.

1. **Create the secret** on the VPS with `openssl rand -hex 32`. Do not paste it into a chat or into GitHub.
2. **Add it to `/opt/upkeep-outreach/vps.env`** as `INTAKE_SECRET=...`. The release script never changes that file, so this has to be done by hand.
3. **Merge the pull request.** The release restarts the app, which picks up the secret and signs everyone out once. If you add the secret after merging, run this in `/opt/upkeep-outreach`:
   `docker compose -f vps.yaml up -d --no-deps --no-build --force-recreate app`
4. **Put the same secret in Upkip's private settings**, along with the address from section 3.
5. **Put Upkip and the landing page online.** Today they run only on the owner's computer, so real clients cannot reach the form yet, and the "Open in Upkip" links will not work for anyone else.
6. **Send one test request** through the real website and check it appears in both Upkip and Outreach.
