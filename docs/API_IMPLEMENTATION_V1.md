# API implementation v1 — the contract as built

**Status: current, not frozen.** This document describes the API this
repository actually serves today. It is generated from the running code and
verified against a running server (see §1.3); it is not a commitment that the
surface will not change, and it does not replace `docs/DOMAIN_DESIGN.md` (the
normative domain design) or `docs/IMPLEMENTATION_CONTRACT.md` (the approved
product interface draft). Where the three disagree, §9 records the difference
instead of hiding it.

Audience: the web client. Everything the front end has to get right is in §3–§8.
Everything the back end owns internally is out of scope.

---

## 1. How this document is produced

### 1.1 The business API is described by a schema, not by prose

`drf-spectacular` renders the OpenAPI 3.0.3 document from the code:

```bash
cd api
uv run python manage.py spectacular --file /tmp/campus-schema.yml --validate
```

`--validate` runs spectacular's own checks; it exits non-zero on an error. At
the time of writing it reports **0 errors, 0 warnings** over 18 paths.

The rendered document is also served, admin-only, at `/api/schema/`
(Swagger UI at `/api/docs/`).

### 1.2 allauth's endpoints are described by allauth

Signup, login, email verification, password reset, logout, TOTP enrolment and
TOTP login are **not implemented in this repository**. They are
django-allauth's headless API. Its specification is served by the same process:

```bash
curl -s http://127.0.0.1:8000/_allauth/openapi.yaml | head
```

That is the authoritative reference for those routes; §7 records only what the
front end needs to know about them beyond the spec, measured from this
deployment.

### 1.3 Everything with a status code in this document was measured

The status codes, payload shapes and error codes below were taken from a real
server on the isolated E2E stack (`ops/e2e-backend.sh start`), through real
HTTP, with real sessions: signup, the verification mail that actually arrived
in Mailpit, the key posted back, login, every business endpoint, and an
operator approving a listing through the Django admin. Nothing here is recalled
from a test's expectations.

---

## 2. Environments and addresses

| | Development | Isolated E2E |
|---|---|---|
| Backend base URL | `http://127.0.0.1:8000` | `http://127.0.0.1:8001` |
| Settings module | `config.settings.local` | `config.settings.e2e` |
| Start it | `./ops/dev-services.sh` + `uv run daphne …` | `./ops/e2e-backend.sh start` |
| Mailpit UI | `http://127.0.0.1:58025` | `http://127.0.0.1:58026` |
| Database | `campus_market_dev` on 55432 | `campus_market_e2e` on 55433 |
| Valkey | 56379 | 56380 |

Both stacks run at once; neither can reach the other's data. `ops/README.md`
documents both, and `docs/BACKEND_STAGE12_REPORT.md` §3 documents the E2E one
in full. The front end talks to whichever one it was pointed at through the
same paths.

The Django admin is at `/admin/` (not a secret path).

---

## 3. Conventions that apply to everything

### 3.1 Authentication is a session cookie

`SessionAuthentication` only. There is no token, no bearer header, no second
login endpoint. Signing in is allauth's (see §7); after that the browser holds
a `sessionid` cookie and every request is authenticated by it.

The SPA is expected to reach the backend **same-origin** (a dev proxy, a
production reverse proxy), which is why `CORS_ALLOWED_ORIGINS` is empty: cookies
stay same-origin, `SameSite=Lax` keeps working, and CSRF behaves in development
the way it does in production.

### 3.2 Writes need `X-CSRFToken`

Every unsafe method (`POST`, `PUT`, `PATCH`, `DELETE`) on both surfaces needs
the CSRF token echoed in the `X-CSRFToken` header. Read the cookie, or call
`GET /api/v1/session/`, which returns the token in its body as `csrfToken`.

A write without it is refused by Django's CSRF middleware **before** reaching
any view, so it does not carry the project's error envelope. It is a plain
`403`.

### 3.3 Two error envelopes, deliberately

**Business API** (`/api/v1/…`) — `campus_market_api/core/errors.py`:

```json
{ "code": "invalid_transition", "detail": "This listing is not awaiting submission." }
```

```json
{ "code": "validation_error", "detail": "The submitted data is not valid.",
  "fields": { "price_cents": ["Ensure this value is greater than or equal to 0."] } }
```

`code` is a stable machine-readable string; the client switches on it. `detail`
is for humans and may be reworded. `fields` is present only on field errors, and
its keys are the request field names.

**allauth API** (`/_allauth/…`) — allauth's own shape, which is **not**
normalised into the above:

```json
{ "status": 401, "data": { "flows": [ … ] }, "meta": { "is_authenticated": false } }
{ "status": 400, "errors": [ { "message": "…", "code": "…", "param": "password" } ] }
```

Keeping them apart is intentional, and the client should keep them apart too:
"the form you are on has a field error" and "the server refused your domain
action" need different handling.

### 3.4 Identifiers, money, time, pagination

- Listings and uploads are **UUID strings**. Users and categories are
  **integers**.
- Money is an **integer number of CNY cents** (`price_cents`). Never a float,
  never a decimal string.
- Timestamps are ISO-8601 UTC with a `Z` suffix.
- Lists are paginated `{count, next, previous, results}`, page size 20,
  `?page=N`, `?page_size=N` (ceiling 100 — the ceiling cannot be lifted).

---

## 4. Trading eligibility — the rule the client must mirror

The server's gate for every publishing and trading action is:

```
canTrade  =  email_verified  AND  state == "ACTIVE"
```

**Role is not part of it.** An operator (`is_staff: true`) whose address is not
confirmed is refused exactly like anyone else; the exemption was removed in this
batch and the full matrix is now enforced. Confirming an address costs an
operator nothing — they keep the role and reach the admin through a separate,
TOTP-gated path (§8).

`GET /api/v1/session/` reports both facts separately
(`user.email_verified`, `user.state`) rather than a pre-computed `can_trade`,
so the client can say *which* leg is missing:

| state | what to show |
|---|---|
| `email_verified: false` | confirm your address |
| `state: "BANNED"` | this account is suspended |
| `state: "DEACTIVATED"` | this account is closed |
| neither, but no session | signed out |

An account whose address becomes unverified *after* signing in keeps its
session and loses its ability to trade — so this must be read from the session
payload, never inferred from "am I logged in".

### 4.1 The permission matrix, per identity

Evaluated against every implemented entry point; the table below is the
`(status, code)` a client actually receives. `core/tests/test_permission_matrix.py`
drives all seven identities through every endpoint and asserts these pairs.

| identity | publish / upload / edit | favourite | read own profile | read an upload's content |
|---|---|---|---|---|
| anonymous | `403 not_authenticated` | `403 not_authenticated` | `403 not_authenticated` | `404 not_found` |
| verified user | **allowed** | allowed | `200` | own: `200`, other's: `404` |
| unverified user | `403 email_not_verified` | **allowed** | `200` | own: `200`, other's: `404` |
| banned (verified) | `403 account_not_active` | `403 account_not_active` | `200` | own: `200`, other's: `404` |
| banned (unverified) | `403 email_not_verified` | `403 account_not_active` | `200` | own: `200`, other's: `404` |
| operator (verified) | **allowed** | allowed | `200` | **any id: `200`** |
| operator (unverified) | `403 email_not_verified` | allowed | `200` | any id: `200` |

Three of these rows are worth stating outright, because they are easy to get
wrong on the client:

- **Favouriting is deliberately looser.** An unverified or unconfirmed account
  may favourite; only a banned one may not. It is private and it commits to
  nothing.
- **Which leg reports first.** When both gates are closed the answer is
  `email_not_verified`, not `account_not_active`. The client's copy is picked
  from the code, and "confirm your address" is the actionable one.
- **Reading an upload's content answers `404`, never `403`.** An id the caller
  may not read is indistinguishable from an id that does not exist — including
  for anonymous callers. Operators are the one exception: an operator may read
  any stored file, which is the point of having them.

---

## 5. The business API, endpoint by endpoint

All paths below are relative to the backend base URL. "Session" means the gate
in §4; where an endpoint is looser, it says so.

### 5.1 `GET /api/v1/session/` — who am I

Public (`AllowAny`). The one call that must succeed for a signed-out visitor.

```json
{ "user": null, "csrfToken": "…" }
```

```json
{ "user": { "id": 6, "email": "…", "nickname": "", "is_staff": false,
            "state": "ACTIVE", "email_verified": true },
  "csrfToken": "…" }
```

The response is the **envelope**, not the user object. `user` is `null` for an
anonymous caller — never a `401`. Calling it also sets the CSRF cookie, which
is why the client calls it on load.

### 5.2 `GET /api/v1/config/` — public deployment configuration

Public. No session, no cookie, and **the same bytes signed in or signed out**.

```json
{ "site_name": "", "campus_name": "", "contact": "", "terms": "",
  "privacy": "", "trade_rules": "", "max_images_per_listing": 9 }
```

- Text fields are **plain text**, rendered escaped by the client. They are not
  HTML and not Markdown.
- An empty string means **this deployment has not configured it**. It does not
  mean "loading", and the server will not substitute a default: the project
  ships no terms, no privacy notice and no contact address of its own, and
  inventing one would be fabricating a campus policy or a way to reach a human.
  The client shows its own clearly-labelled fallback.
- `max_images_per_listing` is published so the listing form can enforce the
  limit **before** uploading anything. It is derived from the domain constant
  the database constraint is built from, so it cannot drift from what the server
  accepts. Do not hard-code `9`.

The payload is read live from settings on every request; a configuration change
does not need a restart.

### 5.3 `GET /api/v1/categories/` — the flat category list

Public. An array, not a page: `[{"id": 1, "name": "教材书籍"}, …]`. `?ordering=id`
or `?ordering=name` is honoured; any other value is **silently ignored** and the
default order is returned (DRF drops unknown ordering fields rather than
refusing them — unlike `sort` on the browse endpoint, which is a `400`).

Categories are seeded by migration. They are not user-managed through this API.

### 5.4 `GET /api/v1/listings/` — browse

Public. Approved, on-sale listings only. Query parameters, and they are exactly
these:

| parameter | meaning |
|---|---|
| `q` | substring match on title **or** description, case-insensitive, ≤100 chars |
| `category` | integer category id |
| `seller` | integer user id — **narrows only**; it cannot reach a draft, a hidden listing or a banned seller's rows |
| `sort` | `newest` (default), `price_asc`, `price_desc`. **A closed set**: an unknown value is a `400`, never a `500` and never a way to order by an unexpected column |
| `page`, `page_size` | pagination; `page_size` ceiling 100 |

`?ordering=` is **not** a second sort on this endpoint and is no longer
advertised by the schema. It used to be: DRF's `OrderingFilter` is a global
default and the browse view builds its own queryset, so the parameter appeared
in the document while doing nothing. A client that sent it would have silently
received `newest`. Use `sort`.

Response: a page of `ListingDetail` (§5.6).

### 5.5 Listing writes

| | |
|---|---|
| `POST /api/v1/listings/` | create a draft → `201 ListingDetail` |
| `PUT`/`PATCH /api/v1/listings/{id}/` | edit → `200 ListingDetail` |
| `DELETE /api/v1/listings/{id}/` | delete a draft → `204` |

The **request** body is the write shape; the **response** is always the full
detail shape, for every one of them:

```json
{ "title": "A used textbook", "description": "Barely read.", "price_cents": 2500,
  "category": 1, "condition": "GOOD", "images": ["<upload uuid>", …] }
```

- `images` is a list of **upload ids**, maximum 9, in display order. When the
  key is present it replaces the whole list — on `PUT` as well as `PATCH`. When
  it is **absent** the current images are left alone, on `PUT` too: `images` is
  not a required field, so "omit it" and "send `[]`" mean different things.
  Send `"images": []` to remove every image.
- `condition` ∈ `BRAND_NEW`, `LIKE_NEW`, `GOOD`, `FAIR`, `WORN`.
- Nothing a client sends can set `moderation_status` or `sale_status`. Those are
  not writable, and sending them is ignored rather than honoured.
- A listing is created as `DRAFT` / `OFF_SHELF` and is invisible to everyone but
  its owner until an operator approves it (§8).

> The schema used to advertise the six-field write shape as the `PUT`/`PATCH`
> **response** as well. It never was — the service returns the refreshed row —
> so a generated client would have expected six fields after a `PATCH` and got
> fifteen. Corrected in this batch; see §10.

### 5.6 `ListingDetail` — the shape every listing read returns

```json
{ "id": "54bfd83c-…", "title": "…", "description": "…", "price_cents": 1500,
  "category": 1, "category_name": "教材书籍", "condition": "GOOD",
  "images": [ { "id": "2e84548a-…", "url": "/api/v1/uploads/2e84548a-…/content/" } ],
  "seller": { "id": 6, "nickname": "e2e-api-doc-sweep2-seller" },
  "sale_status": "OFF_SHELF", "moderation_status": "PENDING",
  "rejection_reason": "", "created_at": "2026-09-13T13:15:13.515856Z",
  "is_favorite": false }
```

- `sale_status` ∈ `OFF_SHELF`, `ON_SALE`, `RESERVED`, `SOLD`.
- `moderation_status` ∈ `DRAFT`, `PENDING`, `APPROVED`, `REJECTED`.
- `rejection_reason` is **owner-or-operator only**; everyone else gets `""`.
- `seller.nickname` falls back to the local part of the seller's address when no
  nickname is set, so it is never empty. **The seller's email address is never
  serialised anywhere in this API.**
- `images[].url` is a **relative** path. It requires a session to fetch and may
  answer `404` for a caller who may not read it (§4.1).
- `is_favorite` is `false` for anonymous readers rather than absent.

### 5.7 Listing state actions

| endpoint | effect | who |
|---|---|---|
| `POST /api/v1/listings/{id}/submit/` | `DRAFT` → `PENDING` | owner |
| `POST /api/v1/listings/{id}/withdraw/` | `PENDING` → `DRAFT` | owner |
| `POST /api/v1/listings/{id}/off-shelf/` | `ON_SALE` → `OFF_SHELF` | owner |

All three answer `200 ListingDetail`, and all three require a verified, active
account (they are trading actions).

A refused transition is `400 invalid_transition` with a human `detail`:

| what the client did | detail |
|---|---|
| submit something already pending | `This listing is not awaiting submission.` |
| edit while pending | `Withdraw the submission before editing.` |
| delete a pending listing | `Only a draft can be deleted.` |

Other refusal codes from these endpoints: `listing_not_owned`,
`listing_incomplete` (submitting with no image), `review_conflict` and
`listing_slot_held` (both `409`, retryable).

On success an approved listing that is edited returns to `PENDING` and loses its
public visibility. `off-shelf` is **not** in the approved interface draft; see
§9.

### 5.8 Favourites

| | |
|---|---|
| `POST /api/v1/listings/{id}/favorite/` | `204` |
| `DELETE /api/v1/listings/{id}/favorite/` | `204` |
| `GET /api/v1/favorites/` | page of `ListingDetail` |
| `GET /api/v1/mine/listings/` | page of `ListingDetail`, the caller's rows at **any** state |

All four need a session; the two writes are idempotent in both directions (the
second `POST` is a `204`, not an error), and favouriting requires only an active
account, not a verified one.

`/api/v1/favorites/` omits a favourite whose listing has since been hidden or
taken down — it drops out of the list rather than rendering as a broken card.
The favourite row survives, so the listing reappears if it becomes public again.

`/api/v1/mine/listings/` has no moderation filter: a seller sees their own
drafts, pending and rejected rows. Both accept `?ordering=` over the fields of
the detail shape.

### 5.9 `GET`/`PATCH /api/v1/profile/` — the caller's own nickname

`{ "id": 6, "email": "…", "nickname": "Seller" }`. Only `nickname` is writable
(≤32 chars, non-blank); `id` and `email` are read-only, and changing an address
is allauth's flow, not this endpoint's. Requires a session — an unverified
account may still read and set its nickname.

### 5.10 Uploads

| | |
|---|---|
| `POST /api/v1/uploads/` | `multipart/form-data`, fields `file` and `kind` → `201` |
| `GET /api/v1/uploads/{id}/` | metadata, **uploader only** → `200` |
| `GET /api/v1/uploads/{id}/content/` | the bytes → `200`, or `404` |

`kind` ∈ `LISTING`, `CHAT`, `EVIDENCE`. The uploader must be verified and active.

```json
{ "id": "2e84548a-…", "kind": "LISTING", "mime": "image/png", "bytes": 126,
  "width": 64, "height": 48, "created_at": "2026-09-13T13:15:12.951784Z" }
```

There is **no list endpoint** — uploads belong to a person, and enumerating them
would expose other people's unbound files.

What the server does to a file, all of which the client can rely on:

- accepts JPEG, PNG and WebP, decided by **decoding the file**, not by its
  declared type or extension; SVG is refused;
- refuses anything over 5 MiB, and anything above 40 megapixels;
- **re-encodes** every image, which strips EXIF and all other metadata, and
  caps the longest edge at 2048 px — so the stored `bytes`/`width`/`height` are
  the server's, and will differ from what was uploaded;
- stores it outside every public path. There is no static route to an upload;
  every read goes through the content endpoint and is authorised per request.

`GET …/content/` answers with `Content-Type` from the server's own decode (never
the client's), `Content-Disposition: inline; filename="<upload id>"` (never the
original file name — that would leak and would be a header-injection surface),
`X-Content-Type-Options: nosniff` and `Cache-Control: private, max-age=300`.

Upload rejection codes (all `400`):

| code | meaning |
|---|---|
| `upload_too_large` | over the byte limit |
| `corrupt_image` | not a decodable image, or not one of the accepted formats |
| `image_too_large` | more pixels than the limit |
| `validation_error` | the request itself is malformed, e.g. an unknown `kind` — check `fields` |

### 5.11 Health

`GET /health/live/` → `200 {"status":"ok"}`.
`GET /health/ready/` → `200 {"status":"ok","problems":{}}`, or `503` with the
failing dependency named in `problems`.

Both sit at the site root, not under `/api/v1/`, and are unauthenticated: the
orchestrator calling them has no session and does not know about API versions.

---

## 6. Error code catalogue

Every `code` the business API can return, and the status it comes with.

| code | status | where |
|---|---|---|
| `not_authenticated` | 403 | any endpoint needing a session |
| `email_not_verified` | 403 | trading, for an account without a confirmed address |
| `account_not_active` | 403 | trading, for a banned or deactivated account |
| `account_not_eligible` | 403 | fallback when a composed gate fails without a specific leg |
| `authentication_failed` | 403 | the session was rejected |
| `permission_denied` | 403 | a role or ownership check with nothing more specific to say |
| `not_found` | 404 | a missing or unreadable object — the two are the same answer |
| `validation_error` | 400 | field errors; `fields` carries them |
| `invalid_transition` | 400 | a state action the listing's state does not allow |
| `listing_not_owned` | 400 | driving someone else's listing |
| `listing_incomplete` | 400 | submitting without an image |
| `invalid_image` | 400 | an image id that is not the caller's, or is not usable |
| `too_many_images` | 400 | more than `max_images_per_listing` |
| `listing_action_denied` | 400 | a domain refusal with no more specific code |
| `review_conflict` | 409 | another operator decided first; retryable |
| `listing_slot_held` | 409 | the listing is held by an order; retryable |
| `upload_too_large` | 400 | |
| `corrupt_image` | 400 | |
| `image_too_large` | 400 | |
| `unsupported_image` | 400 | a decodable image in a format that is not accepted (e.g. GIF) |
| `invalid_upload` | 400 | the upload request itself was not usable |
| `method_not_allowed` | 405 | |
| `not_acceptable` | 406 | |
| `unsupported_media_type` | 415 | |
| `api_error` | varies | an `APIException` with no mapping — treated as a bug |
| `error` | 500 | nothing matched; a server fault |

Two notes on reading this table:

- **`403` for an anonymous caller, not `401`.** DRF's session authentication
  sends no `WWW-Authenticate` header, so DRF downgrades `NotAuthenticated` to
  `403`. The `code` is still `not_authenticated`, which is what a client should
  switch on. Do not build a client that reads `403` as "signed in but not
  allowed".
- **`throttled`/`429` is mapped but not reachable today**: no throttle class is
  configured on any endpoint. It is listed because the envelope supports it, not
  because the server produces it. Rate limiting on the business API is an open
  item, not a property of this build; allauth applies its own limits to its own
  endpoints.

---

## 7. The allauth headless surface

Base path `/_allauth/browser/v1/`. Client identifier `browser` means session
cookie + CSRF, which is what a same-origin SPA wants. Spec:
`GET /_allauth/openapi.yaml`.

The five flows below are the ones the product's screens need. Status codes are
measured on this deployment, not inferred from the spec.

### 7.1 Signup

`POST auth/signup` `{email, password}` →
`401 {"status":401,"data":{"flows":[{"id":"login"},{"id":"signup"},
{"id":"verify_email","is_pending":true}]},"meta":{"is_authenticated":false}}`

A `401` here does **not** mean it failed. Signup succeeded and left a session
that is not yet allowed to do anything: the mail has been sent and
`verify_email` is pending. Read `flows`, not the status code.

`ACCOUNT_SIGNUP_FIELDS` is `["email*", "password1*", "password2*"]`, but the
headless JSON API takes `{"email", "password"}`.

### 7.2 The verification mail

The message arrives over SMTP (dev/E2E: Mailpit). Its subject is
`[Campus Market API] Please Confirm Your Email Address`. The link points at the
**front end**, not the backend:

```
http://127.0.0.1:5273/verify-email?key=Mw%3A1x5k2T%3A…
```

The key sits after the `?`, so allauth percent-encodes it as a query parameter.
The SPA reads `route.query.key`, and its router has **already decoded** it — so
what a client posts back is the decoded value, not the raw link fragment:

`POST auth/email/verify` `{"key": "<decoded>"}`.

Getting this wrong produces `400 invalid_or_expired_key` on a key that is in
fact perfectly valid; the key is not consumed by the failure, so the same link
can be retried. (This bit the first version of the measurement script for this
document.)

A successful verify answers
`401 {"data":{"flows":[{"id":"login"},{"id":"signup"}]},"meta":{"is_authenticated":false}}`
— `verify_email` is gone from the flows, and **the caller is still not signed
in**. The client must then call login (§7.3). Verification is not a login.

Tokens expire after 3 days (`ACCOUNT_EMAIL_CONFIRMATION_EXPIRE_DAYS`).

### 7.3 Login, including the TOTP stage

`POST auth/login` `{email, password}`.

**Ordinary account, verified:** `200`, with
`data.user = {id, display, email, has_usable_password}` and
`meta.is_authenticated = true`. The session cookie is now set.

**Ordinary account, not verified:** `401` with the same `verify_email` pending
flow as signup. Because verification is mandatory, an unverified account cannot
sign in at all.

**Wrong password:** `400`
`{"errors":[{"message":"…","code":"email_password_mismatch","param":"password"}]}`.
Note the shape: `errors[]`, not `code`/`detail`; and `param` names the field.

**An operator with TOTP enrolled:** `401` with
`data.flows = [login, signup, mfa_authenticate]` where `mfa_authenticate` has
`is_pending: true` and `types: ["totp"]`. The session exists but is not
authenticated; **`GET /admin/` answers `302` at this point**. The client then
posts `POST auth/2fa/authenticate` `{"code": "<6 digits>"}`, which answers `200`
and completes the login. A wrong code is `400 incorrect_code` with `param:
"code"`.

Measured, in order, on the E2E stack: password step `401` →
`/admin/` `302` → TOTP `200` → `/admin/` `200` →
`/static/admin/css/base.css` `200`.

### 7.4 Password reset

`POST auth/password/request` `{email}` → `401` with a `reset_password` pending
flow (the mail is sent either way; the response does not reveal whether the
address exists). The mail carries a key in the same `?key=` form, and the client
posts it decoded:

`POST auth/password/reset` `{key, password}`.

The route the mail links to is `/reset-password?key=…`; the signup route is
`/register`, and the "you already have an account" mail links to
`/forgot-password`. Those three paths are the front end's routes and are
configured server-side in `config/settings/base.py` (`_FRONTEND_ROUTES`).

### 7.5 Logout

`DELETE auth/session` — CSRF token required, like every unsafe method.

---

## 8. The operator path (not a REST API)

There is **no moderation REST endpoint**, and the front end does not need one.
Operators review through the Django admin at `/admin/`, which is a separate,
deliberately harder path:

- sign-in goes through allauth's headed pages, which enforce the TOTP stage
  (`MFA_SUPPORTED_TYPES = ["totp", "recovery_codes"]`);
- a staff account **without** an enrolled authenticator is forced into
  enrolment by `core.middleware.StaffMFAEnrollmentMiddleware` before it can
  reach any admin page;
- reviewing runs the same domain services the rest of the system uses
  (`services.approve_listing` / `reject_listing`), with a content-version guard,
  rather than writing status columns;
- the bulk action is `Approve selected`; the per-listing actions are
  `approve`, `reject`, `hide`, `unhide`.

Verified end to end on the isolated stack: operator password → TOTP →
`/admin/listings/listing/<id>/approve/` → the listing reads back as
`moderation_status: APPROVED`, `sale_status: ON_SALE`, and appears in the public
browse list. `ops/e2e-backend.sh admin` provisions such an operator for a test
run, and `docs/BACKEND_STAGE12_REPORT.md` §4 has the command sequence.

Consequence for the client: a seller's listing sits in `PENDING` until a human
approves it. There is no client-triggered approval and no polling endpoint that
reports review progress beyond reading the listing's own `moderation_status`.

---

## 9. Differences from the approved interface draft

`docs/IMPLEMENTATION_CONTRACT.md` is the approved product interface. This is
what the implementation does differently. None of these is a silent change;
each is either a superset, a rename, or work that is not in this batch.

| # | Interface draft | As built | Why |
|---|---|---|---|
| 1 | `session` returns `{user:{id,email,nickname,is_staff}, csrfToken}` | adds `state` and `email_verified` | §4 — the client cannot derive eligibility from `is_staff`. A superset. |
| 2 | `uploads` returns `{id,url}` | `{id,kind,mime,bytes,width,height,created_at}` | The URL is derivable and is already carried by `images[].url` where a client needs it. The server keeps `storage_key` and `sha256` to itself. |
| 3 | `config` lists six fields | seven, with `max_images_per_listing` | §5.2 — the form needs the limit before it uploads. |
| 4 | `POST …/submit/`, `POST …/withdraw/` | plus `POST …/off-shelf/` | Taking your own listing off sale is in the domain design; recorded here because the draft does not list it. |
| 5 | `POST /api/v1/profile/deactivate/` | **not implemented** | Requires the orders and reports modules, which are not in this batch. |
| 6 | conversations, messages, orders, reviews, reports, blocks, notifications, `/ws/notifications/` | **not implemented** | Not in this batch. The front end's routes for them have no backend yet. |
| 7 | — | `condition` is a closed enum of five values | The draft names the field without enumerating it. |

`scripts`/health, pagination, error envelope, `sort`, `?seller=` narrowing,
`rejection_reason` visibility, the image limit and the upload rules all match
the draft.

---

## 10. What changed in this batch

Everything here was found by building or measuring against a running server, not
by review.

1. **The former staff exemption is gone.** `IsVerified` no longer reads
   `is_staff`; an unconfirmed operator is refused trading exactly like anybody
   else, and the admin stays reachable through its own TOTP-gated path. The
   matrix in §4.1 is asserted per identity in
   `core/tests/test_permission_matrix.py`, which also asserts that the
   permission source contains no role check at all.
2. **`/api/v1/config/` exists** — §5.2, including the decision that an
   unconfigured value is reported as empty rather than invented.
3. **The schema described the wrong response for `PUT`/`PATCH …/listings/{id}/`.**
   It advertised the six-field request shape; the server returns the full
   detail shape. A generated client would have been wrong about every edit.
4. **The schema advertised an inert `?ordering=` on the browse endpoint.** The
   parameter is undocumented-in-practice: DRF's `OrderingFilter` is a global
   default and the browse view builds its queryset itself. Removed from the
   document; `sort` is the ordering control. Both halves are pinned by tests —
   that the parameter does nothing, and that the published parameters are the
   ones the view reads.
5. **`GET /api/v1/session/` was documented as returning the user object.** It
   returns an envelope, `{user, csrfToken}`, and the user is `null` when signed
   out. Now documented as `SessionEnvelope`.
6. **Schema generation is warning-free.** `MyFavoritesView` and
   `MyListingsView` build their querysets from the request's user and used to
   fail schema generation.
7. **An E2E cleanup bug: a run that attached an image to its own listing could
   not be cleaned up.** The blocked-upload check asked whether an upload was
   bound to *any* listing image instead of one outside the run, so the ordinary
   case — a run with a photo — was reported as a broken invariant and deleted
   nothing. Found by running the real stack; fixed in
   `e2e_cleanup.RunData.collect`, with a regression test for the case the
   original tests never built, and verified by cleaning up a real run that had a
   listing, an image, an upload and an operator in it.

---

## 11. Regenerating this document

```bash
cd api
uv run python manage.py spectacular --file /tmp/campus-schema.yml --validate   # business API
curl -s http://127.0.0.1:8000/_allauth/openapi.yaml -o /tmp/allauth.yaml       # allauth
uv run pytest -q                                                               # the whole suite
```

The behavioural claims (§4.1, §5, §7) are covered by tests:
`core/tests/test_permission_matrix.py`, `listings/tests/api/test_views.py`,
`core/tests/api/`, `uploads/tests/`, `users/tests/test_e2e_helpers.py`, and
`users/tests/test_accounts_flow.py`. The measured status codes in §7 are also
walked end to end by the E2E smoke run described in
`docs/BACKEND_STAGE12_REPORT.md` §4.
