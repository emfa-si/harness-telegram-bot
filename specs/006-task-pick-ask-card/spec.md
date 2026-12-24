# Feature Specification: Task-pick ask card and attended continuation

**Feature Branch**: `006-task-pick-ask-card`

**Created**: 2026-12-24

**Status**: Draft

**Input**: emfa-si/tasks#53 — bring OpenCode/David task-pick to v2 with an
English Telegram ask card, first-tap-only decisions, and an attended `ok`/`no`
continuation through the normal session path.

## Context

Hermes agents (Carlitos, Fiona) already have a task-pick v2 flow where a
blocked task asks Javier once in Telegram with **✅ Approve / ❌ Reject /
🔗 View on GitHub** buttons and a tap becomes the attended `ok <ID>` / `no <ID>`
continuation. David runs OpenCode, not Hermes, and is bridged by this bot.

This feature adds the bot side: an internal ask endpoint that David calls to
request one card, persisted ask state with tokenized callback data, an atomic
first-tap callback handler, and a continuation submitted through the normal
runner/session path. The endpoint is cluster-internal only (no public ingress).

## Requirements

- **FR-001** `POST /internal/ask` accepts JSON `{issue, request_id, what}` and
  sends exactly one English card to the configured private ask chat (default:
  the lowest allowlisted user id). Link is
  `https://github.com/emfa-si/tasks/issues/<issue>`.
- **FR-002** The card text is `#<issue> needs your OK: <what>` with no
  `Reply here…` line, and inline buttons **✅ Approve**, **❌ Reject** and
  **🔗 View on GitHub** (URL button).
- **FR-003** Callback data is tokenized (`k:<token>:ok` / `k:<token>:no`) and
  persisted in SQLite. Repeating the same `request_id` does not send a second
  card; the existing status/token/message id is returned.
- **FR-004** Only an allowlisted user can decide; only the first tap counts.
  Later taps answer `Already resolved`. A tap from another chat is refused.
- **FR-005** On approval the card is edited to
  `✅ Approved by Javier — <UTC>` and on rejection to
  `❌ Rejected by Javier — <UTC>`, removing Approve/Reject and keeping only
  **🔗 View on GitHub**.
- **FR-006** A decision enqueues the same attended turn a typed Telegram
  message creates (`ok <ID>` / `no <ID>`) through the normal runner and
  session path, so David continues in the conversation.
- **FR-007** All button, toast, status and error text is English-only.
- **FR-008** Invalid input is rejected with HTTP 400 and no card; a Telegram
  send failure is HTTP 502 and marks the ask `send_failed` so a retry can send
  a new card.
- **FR-009** The endpoint is reachable only inside the cluster through the bot
  Service; no public ingress or DNS is added.
- **FR-010** No secret is logged or returned; the response contains only
  `status`, `token` and `message_id`.

## User Scenarios & Testing

### User Story 1 - David asks once and Javier gets a card

David's task-pick cron stops on a blocked task, comments the pending request,
relabels the Issue, and calls `/internal/ask`. Javier receives one Telegram card
with the issue number, a short English summary and the three buttons. A second
call with the same `request_id` returns the existing card instead of sending
another.

### User Story 2 - A tap becomes the attended continuation

Javier taps **✅ Approve**. The card is edited with the UTC approval line and
only the GitHub link button; the bot submits `ok <ID>` as an attended turn in
his private conversation with David. A later tap answers `Already resolved`
and does nothing. **❌ Reject** does the same with `no <ID>`.

### User Story 3 - Unauthorized or invalid taps change nothing

A non-allowlisted user or a callback from another chat cannot decide. An
unknown token answers `Unknown request`. The ask remains open until a valid
allowlisted tap decides it.

## Done when

- [x] Ask endpoint, persisted ask state, tokenized callbacks, atomic first tap,
      card edit, attended continuation, and English-only copy are implemented.
- [x] Unit/integration tests cover send, idempotency, approve, reject, second
      tap, unauthorized, wrong chat, unknown token, validation and send failure.
- [x] Full test suite and lint pass.
- [x] Version/changelog updated
- [ ] Image published; deployment pinned by digest in the owning record
