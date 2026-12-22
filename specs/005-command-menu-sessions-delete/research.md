# Research: slash command menu and session removal

**Date**: 2026-12-21

## What native Hermes does

Source read: `NousResearch/hermes-agent` at the pinned deployment commit
`2e0157dd930767521e3f9ed1a7f61a7b59a0576d` and current `main`
(`plugins/platforms/telegram/adapter.py`, `hermes_cli/commands.py`,
`hermes_cli/commands_platforms.py`, `gateway/slash_commands_session.py`).

Observed:

- The Telegram adapter registers the command menu after connect with
  `bot.set_my_commands(bot_commands, scope=...)` for
  `BotCommandScopeDefault`, `BotCommandScopeAllPrivateChats` and
  `BotCommandScopeAllGroupChats` (`_register_command_menu`, adapter.py:2501).
  That registration is what makes Telegram's client show the command popover
  with descriptions when typing `/`; it is not just BotFather state.
- Descriptions are capped at 256 characters and Unicode dashes are folded to
  ASCII `-` because BotFather rejects them (`commands_platforms.py`).
- `hermes` maps legacy `sessions`/`switch` names to `resume`; the resume
  listing supports number/id/title, search and admin `all`.
- Hermes' Telegram gateway does not expose a delete button; removal lives in
  the Hermes CLI (`hermes sessions delete <id>`) and web dashboard. The user
  asked for removal from the Telegram `/sessions` surface, so this repository
  adds it with a confirmation guard while keeping the Hermes list/resume
  semantics.

## Decisions taken for this repository

| Question | Decision | Why |
|---|---|---|
| How to make the popup appear | Call `setMyCommands` at startup for default/private/group scopes | Matches Hermes; repository is the source of truth; no BotFather edit needed |
| Menu contents | 14 canonical commands, no aliases | Aliases (`switch`) would duplicate rows; every handler is reachable |
| Menu failure | Log warning, continue startup | A Bot API hiccup must not take down polling |
| Delete syntax | `/sessions delete <target>` plus `remove`/`rm` aliases | Same target grammar as resume; `delete` matches Hermes CLI wording |
| Confirmation | Inline Delete/Cancel buttons after the command | Destructive action must be explicit; avoids accidentally deleting on a typo |
| Who may confirm | Only the user who issued the delete command | Buttons are visible to the whole chat; requester binding prevents a bystander from confirming |
| Busy behaviour | Refuse while conversation busy or target session active anywhere | A run owns the session; deleting under it would corrupt the transcript |
| Non-admin scope | Only sessions bound to own `(chat_id, thread_id)` | Same ownership rule as resume; no disclosure of other chats |
| Gone session | Return `False` from backend, still clean bindings | Idempotent cleanup after harness reset; honest wording |
| Store cleanup | Delete every binding for the id, clear active pointer, keep turns | Sessions can be bound in more than one chat; audit rows stay |
| Listing cache | Drop any remembered listing containing the deleted id | Shifts numbering; safe to ask for `/sessions` again |

## OpenCode API

`https://opencode.ai/v2/openapi.json` documents
`DELETE /api/session/{sessionID}` -> 204, operation `session.remove`,
"Delete a session and its child sessions", 404 `SessionNotFoundError`.
The client maps 404 to `SessionGone`; the backend converts that to `False`
(already absent) and lets other errors propagate.

## Pi API

A Pi session is a JSONL file under `PI_SESSION_DIR` plus an optional cached
`pi --mode rpc` child. Deletion closes the cached child (if any), removes the
file, and returns `True`; a missing file returns `False`.

## Alternatives rejected

- **BotFather `/setcommands` only**: manual, per-bot, not in the repository,
  and drifts on every deploy.
- **Delete on the first command, no confirmation**: a typo on a numbered list
  would irreversibly remove the wrong session.
- **Soft delete (remove binding only)**: the harness session would come back
  as `unassigned` in `/sessions all` and keep consuming storage.
- **Per-row delete buttons in the listing**: clutters the list and increases
  accidental taps; the explicit command + confirm keeps the existing row shape.
