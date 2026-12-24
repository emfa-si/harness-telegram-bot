# Implementation Plan: Task-pick ask card and attended continuation

**Branch**: `006-task-pick-ask-card` | **Date**: 2026-12-24 | **Spec**: [spec.md](spec.md)

## Summary

Add an internal `POST /internal/ask` endpoint to the existing FastAPI health
server (same port, cluster-only), backed by a new SQLite `asks` table. The
endpoint validates `{issue, request_id, what}`, sends one Telegram card with
**✅ Approve / ❌ Reject / 🔗 View on GitHub**, and returns only
`{status, token, message_id}`. Callbacks with prefix `k:` atomically claim the
first decision, edit the card to the English decision line with only the GitHub
button, and submit `ok <ID>` / `no <ID>` to the normal `Runner` as an attended
turn in the ask chat.

## Technical Context

- Python 3.12, FastAPI (existing), python-telegram-bot 22.5, SQLite.
- No new dependency, no new secret, no new env var required.
- `asks` table added in schema v8 (`token` PK, `request_id` indexed, status,
  choice, decision metadata).
- Callback data `k:<token>:ok|no` stays well under Telegram's 64-byte limit.

## Architecture

```text
app/store.py            schema v8 asks table + create/mark/get/claim methods
app/config.py           optional ASK_CHAT_ID (default lowest allowed user id)
app/health.py           create_app(..., ask_handler) + POST /internal/ask
app/telegram/keyboards.py  ask_keyboard / ask_decided_keyboard
app/telegram/app.py     create_ask_card, _callback_ask, _submit_ask_continuation
app/main.py             wire bot_app.create_ask_card into create_app
tests/unit/test_asks.py            store atomic claim and idempotency
tests/integration/test_task_pick_ask.py  endpoint + card + callbacks + continuation
tests/unit/test_health.py          schema version 8
```

## Key decisions

- Reuse the existing health FastAPI app and port 8080; the deployment binds it
  to `0.0.0.0` and exposes a cluster-internal Service + NetworkPolicy allowing
  ingress from the David pod only. No public ingress.
- `ask` state is its own table rather than overloading `pending_interactions`,
  because ask tokens are callback-addressed and need request-id idempotency.
- The continuation is a synthetic `Inbound` with a negative unique `update_id`
  submitted to `Runner.submit`, so it uses the same queue, session binding,
  streaming, and turn audit as a typed message.
- `claim_ask` uses `BEGIN IMMEDIATE` with a conditional `UPDATE`, so two taps
  racing cannot both win.

## Constitution Check

| Gate | Status |
|---|---|
| Spec committed before code | Pass |
| Every FR maps to a test | Pass (traceability in tasks.md) |
| Full suite offline | Pass target; fake messenger and fake OpenCode only |
| No secret in code/tests/logs | Pass; response exposes only status/token/message_id |
| Schema migrates forward in place | Pass; `CREATE TABLE IF NOT EXISTS asks` + version bump |
| One code path for both backends | Pass; continuation uses Runner, no backend branch |
| Telegram callback_data <= 64 bytes | Pass; 10-char token |

## Verification

`make test`, `make lint`, offline. Live end-to-end with `@emfasi_test_bot` is
recorded separately in `emfa-si/arch-k3s` (requires the test bot Secret).
