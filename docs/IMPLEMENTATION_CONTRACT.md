# v1 implementation contract

The approved product is a single-campus Chinese C2C marketplace. No payments, shipping, AI, phone identity, or legacy API compatibility. New implementation lives in api/, web/, ops/. Old apps remain reference-only until replacement validated.

## API contract draft (pending design review)

Status: draft, not yet frozen. See TASKS.md P03–P05 for domain, compatibility and joint frontend/backend review. Confirm actual allauth endpoints and state transitions before coding against this contract.

Same origin, HttpOnly Django session + CSRF. Allauth account APIs at /_allauth/browser/v1/. Frontend GET /api/v1/session/ gets {user:null|{id,email,nickname,is_staff},csrfToken}. Use X-CSRFToken for writes. Account signup POST /_allauth/browser/v1/auth/signup {email,password}, login POST .../auth/login {email,password}, logout DELETE .../auth/session, password request POST .../auth/password/request {email}, reset POST .../auth/password/reset {key,password}, verify POST .../auth/email/verify {key}. Verify actual allauth OpenAPI when implementing. Verification mandatory to trade.

Business APIs use HTTP error codes, errors {code,detail,fields?}; money integer CNY cents. ISO timestamps UTC. Paginated lists {count,next,previous,results}. UUID string business IDs, integer user IDs. POST returns 201 or 200. PUT/PATCH returns entity, DELETE 204. State actions use POST.

- GET /api/v1/config/ {site_name,campus_name,contact,terms,privacy,trade_rules}; public.
- GET /api/v1/categories/ flat [{id,name}].
- GET /api/v1/listings/?q=&category=&sort=newest|price_asc|price_desc&page= public approved only; filter seller optional MUST NOT broaden visibility.
- GET/POST /api/v1/listings/; GET/PATCH /api/v1/listings/{id}/. POST creates DRAFT. Body {title,description,price_cents,category,condition,images:[uploadId]}. Detail {id,title,description,price_cents,category,category_name,condition,images:[{id,url}],seller:{id,nickname},sale_status,moderation_status,rejection_reason,created_at,is_favorite}. Nonpublic only owner/staff. Rejection reason only owner/staff.
- POST listings/{id}/submit/ -> PENDING; POST .../withdraw/ -> OFF_SHELF. Approved edit removes public visibility and becomes PENDING. Cannot edit reserved listing. Re-submit reopens unsold goods for audit.
- GET /api/v1/mine/listings/; GET /api/v1/favorites/; POST/DELETE /api/v1/listings/{id}/favorite/.
- POST /api/v1/uploads/ multipart {file,kind:listing|chat}; returns {id,url}; image JPEG/PNG/WebP <=5MB, re-encode strip EXIF, no SVG. Private chat files protected. Up to 9 images/listing.
- GET/PATCH /api/v1/profile/ {nickname}; POST /api/v1/profile/deactivate/ requires no active orders/reports; anonymize.
- GET /api/v1/conversations/; POST /api/v1/conversations/ {listing:id} idempotent per buyer/listing. Returns {id,listing:{id,title,cover},other_user:{id,nickname},unread_count,last_message}. GET conversations/{id}/messages/?after=&page=; POST same {client_id:uuid,text,attachment?:uploadId}; GET page uses ascending chronological order; sender retry returns same message. Message {id,client_id,sender_id,text,attachment_url,created_at,kind}. POST conversations/{id}/read/ {message_id}. WebSocket /ws/notifications/ session-authenticated sends {type:message|order|notification,...}; client reconnect REST reload authoritative data.
- GET /api/v1/orders/; POST /api/v1/orders/ {listing,meeting_at,meeting_place,note}; GET /api/v1/orders/{id}/; POST .../accept/, .../cancel/ {reason}, .../confirm/, .../report/ {reason}. Header Idempotency-Key UUID on order actions. Returned {id,listing,listing_title,price_cents,buyer:{id,nickname},seller:{id,nickname},status,meeting_at,meeting_place,note,buyer_confirmed,seller_confirmed,expires_at,created_at}. Status REQUESTED, RESERVED, AWAITING_CONFIRMATION, COMPLETED, CANCELLED, EXPIRED, FROZEN. Seller accept atomically reserves exactly one listing; closes competing requests. 24h unanswered request expiry; reserved expiry meeting+24h. One confirm locks permanently until other confirm or staff case resolution, >48h escalates FROZEN. No auto-sale. No cancel after first confirm.
- POST /api/v1/orders/{id}/review/ {rating:1..5,text}; once per side completed only. GET /api/v1/users/{id}/reviews/.
- GET/POST /api/v1/reports/ {listing?,order?,message?,reason}; own reports only. Exactly one target. Open reported order freezes it. Block via POST /api/v1/blocks/ {user_id}; GET list; DELETE blocks/{user_id}/. Blocks prohibit new messages/orders in both directions, not existing order actions.
- GET /api/v1/notifications/; POST notifications/{id}/read/.
- Health GET /health/live/ and /health/ready/.

## Rules

DB transaction and partial unique index enforce one RESERVED/AWAITING_CONFIRMATION/FROZEN order per listing; all accept/cancel/confirm transitions row-lock listing then order in consistent order. Order content/price immutable snapshot. Account ban revokes sessions, freezes active orders, removes public listings. Staff actions use same domain service, not raw editable statuses. Private conversations only through report-bound audited staff views. TOTP mandatory admin.

## Frontend

Routes /, /login, /register, /verify-email, /forgot-password, /reset-password, /goods/:id, /publish, /goods/:id/edit, /mine, /favorites, /messages, /messages/:id, /orders, /orders/:id, /settings, /terms, /privacy. Use real APIs no production fake seed data. Chinese, mobile-first, keyboard accessible. Product surface first, simple ink/white and vivid red accent consistent existing brand. UI uses shadcn-vue/Reka primitives, loading/error/empty states. PWA static assets only, never auth/API cache. SMTP dev uses Mailpit. Production credentials stay env and fail closed.

## Ownership

Codex owns planning, task coordination, documentation and independent acceptance only; it does not develop application, test or deployment code. Claude (DeepSeek Flash) owns api/, ops/, CI and coordinated root deployment configuration. OpenCode (Kimi K3) owns web/ and browser tests. Local Ollama (Qwen3 8B) handles bounded helper tasks with explicitly assigned files; it must not write files concurrently owned by another developer. Verify actual runtime models before assigning work. TASKS.md is the authoritative task and ownership ledger. No agent deletes legacy apps, commits, deploys, buys services, or modifies another developer's files without coordination.
