# Verification: slash command menu and session removal

**Date**: 2026-12-21
**Branch**: `005-command-menu-sessions-delete`
**Environment**: dev container (Python 3.12.16 via uv, no Docker, no Telegram token, no live harness)

## Offline gate

`make` is not installed in this container, so the Makefile targets were run
directly as the same commands:

```
$ .venv/bin/python -m pytest -q
273 passed, 1 warning in 13.34s

$ .venv/bin/python -m ruff check app tests
All checks passed!
```

Baseline before the change: 244 passed. New tests: 29.

What they cover, by requirement:

| Area | Tests |
|---|---|
| 14 canonical menu names, unique, telegram name regex, description limits, no Unicode dashes | `tests/unit/test_commands.py` |
| Startup registers default/private/group scopes with the canonical list; failure logged and startup continues | `tests/integration/test_command_menu.py` |
| Delete/remove/rm parsing, `all` ordering, usage, footer | `tests/unit/test_sessions.py` |
| Deleting removes every chat's bindings, clears active pointers, keeps turns | `tests/unit/test_store.py` |
| OpenCode `DELETE /api/session/{id}` and 204/404 mapping | `tests/contract/test_opencode_client.py` |
| Both backends delete through the same protocol method | `tests/contract/test_backend_protocol.py` |
| Pi closes cached child and removes JSONL file; absent file returns False; paths outside session dir or non-.jsonl refused | `tests/unit/test_pi_backend.py` |
| Prompt-before-delete, confirm, cancel, active pointer clear and fresh next session, gone-session cleanup, admin unassigned, busy refusal, non-admin isolation, non-admin bound-elsewhere refusal, wrong user, wrong chat, stale token, usage, aliases, ambiguity, harness failure, listing numbering forgotten | `tests/integration/test_sessions_command.py` |
| Callback data <= 64 bytes with large chat/thread ids; every menu command has a handler | `tests/unit/test_commands.py`, `tests/integration/test_command_menu.py` |

## Not verified here

This container has no Docker, no Telegram token, no live harness, and cannot
deploy. The following are therefore **not observed**, only documented:

- a real Telegram client showing the command popup after `set_my_commands`;
- a real delete against the live OpenCode server or Pi session directory;
- the image build and GHCR publish (CI runs on `main`, which this branch does
  not push to);
- deployment to `david-bot` in `corp-david` (requires an `arch-k3s` change
  merged by the operator).

## Peer review

One `m365-consult` pass (Claude Sonnet 5.5, the configured equivalent of
`sonnet55`). Findings and disposition:

| # | Finding | Disposition |
|---|---|---|
| 1 | Pi `delete_session` should enforce containment and `.jsonl` suffix | Fixed — resolves against `PI_SESSION_DIR`, refuses outside paths/non-jsonl with `HarnessError`; test added |
| 2 | Admin `all_chats` path ignored remembered listing, risking number drift on delete | Fixed — remembered listing is preferred for every target; `all` requery only when none |
| 3 | Delete busy-check/token race and double-tap | Fixed — token popped before await, restored on harness error, `_deleting` guard added; cross-chat turn race remains covered by the runner's existing `SessionGone` cleanup |
| 4 | Non-admin could delete a session bound in another chat while ownership check is per-chat | Fixed — new `Store.session_bound_elsewhere`; non-admin refused when bound elsewhere, admin remains global |
| 5 | Confirmation copy said "harness" and did not name global removal | Fixed — copy now says deletes the session and removes it from every chat |
| L1 | Callback data size with large ids | Fixed — test with `-1001234567890` and `9999999999` asserts <= 64 bytes |
| L2 | Parse mode/escaping for title | Not applicable — `_reply` and `edit_text` send plain text (no `markdown=True`) |
| L3 | `_choices` lifetime | Existing bounded map clears above 400 entries; delete tokens are consumed and expire on restart; no new policy |
| L4 | `delete`/`remove`/`rm` now reserved first words | Accepted — documented in the command contract; users can quote/no need since titles rarely start with those words |
| L5 | Dead catch in `OpenCodeBackend.delete_session` | Fixed — client now lets `SessionGone` propagate and backend maps it to `False`; client test expects `SessionGone` |
| L6 | Call `cancel_pending_for_session` before backend delete | Rejected — cancelling pending turns before a failed delete would lose an approval prompt; races are closed by `_deleting` and the runner's `SessionGone` cleanup |
| L7 | Every menu name needs a handler | Fixed — test asserts `hasattr(BotApp, "_cmd_<name>")` for all 14 menu entries |

Remaining accepted risk: a turn in another chat that starts between the busy
check and the harness delete fails with the runner's normal session-gone
message and clears its binding; no data is corrupted.
