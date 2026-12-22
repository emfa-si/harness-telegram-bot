# Implementation Plan: Slash command menu and session removal

**Branch**: `005-command-menu-sessions-delete` | **Date**: 2026-12-21 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/005-command-menu-sessions-delete/spec.md`

## Summary

Publish the bot's canonical slash-command list to Telegram with `setMyCommands`
on startup for default, private and group scopes (mirroring native Hermes
`_register_command_menu`), and add `/sessions delete <target>` (aliases
`remove`, `rm`) with an inline Delete/Cancel confirmation. Confirmation calls
the shared backend protocol's new `delete_session` (OpenCode `DELETE
/api/session/{id}`, Pi file removal/process close), clears all bindings and
active conversation pointers, cancels pending interactions and refreshes the
dashboard.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: python-telegram-bot==22.5 (`BotCommand`, `BotCommandScopeDefault`, `BotCommandScopeAllPrivateChats`, `BotCommandScopeAllGroupChats`), httpx, sqlite3; no new dependency.

**Storage**: SQLite on `/data`; no schema change. Deleting a session removes
`session_bindings` rows and clears `conversations.active_session_id`.

**Testing**: pytest, offline fakes (MockTransport for OpenCode, fake RPC for
Pi, AsyncMock for the Telegram application).

**Target Platform**: existing linux container; no runtime change.

**Project Type**: Telegram bridge (single service, two backends).

**Performance Goals**: menu registration is three Bot API calls at startup;
delete is one harness call plus one SQLite transaction; listing stays one
query.

**Constraints**: no prompt text stored; no new secret; no backend-specific
branch in `app/telegram/`; Telegram `callback_data` stays <= 64 bytes.

**Scale/Scope**: one operator, several chats/topics, tens of sessions per chat.

## Constitution Check

| Gate | Status |
|---|---|
| Spec committed before code | Pass — `specs/005-command-menu-sessions-delete/spec.md` |
| Every FR maps to a test | Pass — traceability in `tasks.md` |
| Full suite offline (`make test`) | Pass target; fakes only |
| No secret in code/tests/logs | Pass — no new configuration, no token logging |
| Redaction test unaffected | Pass — menu descriptions and delete copy contain no prompt text |
| Schema migrates forward in place | Pass — no schema change |
| Conversation ownership | Pass — non-admin resolution scoped to `(chat_id, thread_id)`; confirmation restricted to requester |
| One code path for both backends | Pass — Telegram calls `Backend.delete_session` only |
| Command-menu failure non-fatal | Pass — logged warning, startup continues |

No violation to justify.

## Architecture

```text
app/telegram/commands.py        canonical MENU_COMMANDS() list + HELP update
app/telegram/app.py             register command menu in on_startup;
                                /sessions delete parsing/handler, callback,
                                shared target resolution, forget listing
app/telegram/sessions.py        Args.delete flag; parse delete/remove/rm;
                                format_listing footer mentions delete
app/telegram/keyboards.py       delete_session_keyboard(chat, thread, token)
app/backends/base.py            Backend.delete_session(ref) -> bool
app/backends/opencode/client.py DELETE /api/session/{id}
app/backends/opencode/backend.py delete_session maps SessionGone -> False
app/backends/pi/backend.py      close cached process, unlink session file
app/store.py                    delete_session_bindings(session_id) -> int
tests/fakes/opencode.py         DELETE handler
tests/unit/test_commands.py     menu shape/limits
tests/unit/test_sessions.py     parse delete/remove/rm, footer
tests/unit/test_store.py        delete bindings/clear active/keep turns
tests/unit/test_pi_backend.py   delete session file + proc
tests/contract/test_backend_protocol.py  delete parity both backends
tests/contract/test_opencode_client.py   DELETE request/status mapping
tests/integration/test_command_menu.py   startup scopes + failure
tests/integration/test_sessions_command.py delete prompt/confirm/cancel/guards
```

### Command menu

`commands.menu_commands()` returns ordered `(name, description)` pairs for the
14 canonical commands. `BotApp.on_startup` builds `BotCommand` rows and calls
`application.bot.set_my_commands(commands, scope=...)` for
`BotCommandScopeDefault`, `BotCommandScopeAllPrivateChats` and
`BotCommandScopeAllGroupChats`, catching and logging each failure.

### Delete flow

`/sessions delete <target>` parses through `sessions.parse_args` (keyword
`delete`/`remove`/`rm`, combined with `all`), resolves the same target through
the same remembered-listing/chat-scoped/admin rules as resume, enforces
ownership and busy checks, and replies with a confirmation message plus
buttons carrying `x:<chat>:<thread>:<token>:1|0`. The token is stored in
`_choices` as `("x", session_id, requester_id, title)`. The callback checks
chat/topic, kind, requester, ownership and busy again, calls
`backend.delete_session`, cleans the store, forgets remembered listings
containing the id, refreshes the dashboard when the conversation was active,
and edits the prompt with the result.

### Storage

`Store.delete_session_bindings(session_id)` deletes every `session_bindings`
row with that id, returns the row count, and clears
`conversations.active_session_id` (and updates `updated_at`) for any
conversation pointing at it. `turns` rows are kept for audit.

## Project Structure

### Documentation (this feature)

```text
specs/005-command-menu-sessions-delete/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── command-menu.md
│   └── session-command.md
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
app/telegram/{commands,app,sessions,keyboards}.py
app/backends/base.py
app/backends/opencode/{client,backend}.py
app/backends/pi/backend.py
app/store.py
tests/fakes/opencode.py
tests/unit/{test_commands,test_sessions,test_store,test_pi_backend}.py
tests/contract/{test_backend_protocol,test_opencode_client}.py
tests/integration/{test_command_menu,test_sessions_command}.py
README.md, CHANGELOG.md, docs/sessions.md, pyproject.toml
```

## Complexity Tracking

No violations.
