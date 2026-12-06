# RapidSwap development starter
Not production-ready. No funds should be sent. Live execution is deliberately blocked even if ENABLE_LIVE_SWAPS is set. The API adapter implements documented SimpleSwap v3 quote/range and existing-order lookup requests; no credentials were available to verify response schemas. No fake prices, deposits, or statuses are generated.

## Run locally
Python 3.11+; `pip install -r requirements.txt`; set `COOKIE_SECURE=no` for local HTTP only; optionally set `ADMIN_EMAIL` and `ADMIN_PASSWORD` (16+ characters) in the environment before starting; `uvicorn app:app --host 127.0.0.1 --port 8000`; open http://127.0.0.1:8000. Register via UI; admin uses same login then footer Admin link. Admin bootstrap never overwrites existing accounts. SQLite schema is created automatically. Set SIMPLESWAP_API_KEY to your own authorized partner key for estimates; do not commit it. Provider docs: https://simpleswap.io/en/affiliate-program/help-center/article/public-api-guide

## Hosting
Build `docker build -t rapidswap .`; mount persistent storage at /data; deploy behind HTTPS; set PUBLIC_ORIGIN to exact HTTPS origin and COOKIE_SECURE=yes. Use a private staging environment. No hosting service or credentials were supplied; no live URL is claimed.

## Remaining work / launch blockers
Provider certification, strict response schema parsing, wallet checksum/network/memo validation, quote binding and expiry, idempotent creation/reconciliation, authenticated webhooks or background status polling, provider fee breakdown, account recovery/email verification, MFA, rate limiting, hardened session and CSRF review, admin permissions and audit coverage, policy review and applicable licensing/AML/KYC controls, production database/backups and monitoring, full page/content system, currency logos and dynamic catalog, user profile/filter UI, transaction detail UI, support workflow, accessibility and browser/mobile testing. No production funds until all are addressed. Public market price fallback is intentionally omitted rather than presenting an indicative market rate as a swap quote.
