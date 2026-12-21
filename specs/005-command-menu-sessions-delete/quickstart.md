# Quickstart: slash command menu and session removal

## Offline checks

```bash
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -r requirements-dev.txt
make test
make lint
```

Expected: all tests pass and ruff reports clean.

## What the tests prove

- `tests/unit/test_commands.py` — the 14 canonical menu commands are valid
  Telegram names, unique, descriptions <= 256 chars without Unicode dashes.
- `tests/integration/test_command_menu.py` — startup calls `set_my_commands`
  for default, private and group scopes with the canonical list; a failing
  call is logged and startup still identifies the bot.
- `tests/integration/test_sessions_command.py` — `/sessions delete` prompts and
  does not delete; confirm deletes harness session, binding and active pointer;
  cancel keeps it; busy, non-admin, wrong-user and stale-token cases refuse.
- `tests/unit/test_store.py` — deleting a session removes bindings in every
  chat, clears active pointers and keeps turns.
- `tests/contract/test_opencode_client.py` — DELETE request path and 204/404
  mapping.
- `tests/contract/test_backend_protocol.py` and
  `tests/unit/test_pi_backend.py` — both backends delete through the same
  method; Pi closes the cached child and removes the file.

## Live verification (operator, after merge and image publish)

1. Merge the feature branch to `main`; CI publishes
   `ghcr.io/legido-ai/harness-telegram-bot:0.5.0`.
2. Update the bot image and restart it.
3. In Telegram, open a private chat with the bot and type `/`: the command
   popover lists the canonical commands with descriptions.
4. `/sessions` shows the list; `/sessions delete <number>` shows the
   confirmation keyboard; Confirm removes the row and the harness session;
   Cancel changes nothing.
