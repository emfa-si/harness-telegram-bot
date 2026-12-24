# Verification: Task-pick ask card and attended continuation

**Date**: 2026-12-24 (UTC)
**Branch**: `david/2026-12-24-task-pick-v2` (stacked on `main@c6c3c6f`)
**Version**: 0.6.0

## Offline suite (measured 2026-12-24T18:28Z)

Run in `.venv` (Python 3.12) with the fake Telegram messenger and fake
OpenCode server only; no network, no real bot token.

```
$ .venv/bin/python -m pytest -q
291 passed, 1 warning in 13.85s

$ .venv/bin/python -m ruff check app tests
All checks passed!
```

Coverage added by this change:

- `tests/unit/test_asks.py`: schema v8 store idempotency per `request_id`,
  send-failed retry with a fresh token, first-tap-only `claim_ask`, wrong chat,
  unknown token, and refusal while a card is still sending.
- `tests/integration/test_task_pick_ask.py`: endpoint validation, card copy
  and English buttons, one card per `request_id`, send failure -> 502 ->
  retry, approve/reject card edit and continuation (`ok <ID>` / `no <ID>`),
  second tap `Already resolved`, unauthorized user and wrong chat refused,
  unknown token/invalid choice, edit failure still runs continuation, and
  startup resume of a decided ask without duplicate turns.

## Not yet measured

- Live end-to-end on `@emfasi_test_bot` requires the test bot Secret/drop file
  (`corp-david-apps/test-telegram` was deleted 2026-12-22) and a published
  0.6.0 image (GitHub Actions publishes on merge to `main`). Recorded in
  `emfa-si/arch-k3s:docs/david-deployment.md` when completed.
