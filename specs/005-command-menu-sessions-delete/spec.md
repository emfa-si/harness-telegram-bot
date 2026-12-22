# Feature Specification: Slash command menu and session removal

**Feature Branch**: `005-command-menu-sessions-delete`

**Created**: 2026-12-21

**Status**: Draft

**Input**: User description: "Please improve the telegram harness bot. I want same experience as native Hermes bot when it comes (see screenshot) of slash commands. When you type slash a popup with options should appear. Also make sure slash sessions is implemented, same as Hermes, so we can recover sessions, remove them, etc"

## Context

The bot already implements `/sessions` browse and resume (0.4.0/0.4.1), but the
Telegram command menu is not registered by the bot: the popup shown when a
user types `/` is BotFather state and is not part of the repository. Also,
`/sessions` can list and resume sessions but cannot remove them, so stale or
unwanted sessions stay in both the chat's list and the harness.

This feature brings the two gaps together:

- the bot registers its own slash-command menu at startup, the way the native
  Hermes bot does, so typing `/` shows the command popover with descriptions;
- `/sessions` gains a confirmed removal path (`/sessions delete <target>`, with
  `remove` and `rm` aliases) that deletes the session in the harness and clears
  its bindings in the bot database.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Slash popup shows the bot's commands (Priority: P1)

A human opens a private chat or a group and types `/`. Telegram shows the
bot's command popover with each command and a one-line description, matching
the native Hermes bot experience. The list is published by the bot on startup,
so a redeploy with a new command updates the menu without operator action in
BotFather.

**Why this priority**: This is the visible parity request in the screenshot;
without it users must remember commands or read `/help`.

**Independent Test**: Call startup with a fake Telegram bot and assert the
bot receives a command menu for the default, private and group scopes with
the canonical command names and descriptions. A failure in the menu call must
not prevent the bot from starting.

**Acceptance Scenarios**:

1. **Given** the bot starts successfully, **When** it identifies itself,
   **Then** it registers its command menu with Telegram for default, private
   chat and group chat scopes.
2. **Given** the menu is registered, **When** Telegram displays it,
   **Then** every canonical command the bot supports is present with a short
   description and no alias duplicates.
3. **Given** Telegram rejects the command-menu call, **When** startup
   continues, **Then** the failure is logged and the bot still polls and
   answers messages.
4. **Given** a new command is added to the bot, **When** the bot restarts,
   **Then** the menu published to Telegram includes it.

---

### User Story 2 - Remove a session from `/sessions` (Priority: P1)

A human lists sessions with `/sessions`, then sends `/sessions delete 2` (or an
id, suffix or title). The bot shows the target session and asks for explicit
confirmation with Delete and Cancel buttons. Confirming deletes the session
from the harness and removes its bindings from the bot, so it no longer
appears in the list. Cancelling changes nothing.

**Why this priority**: The user asked for the list to be usable to recover and
remove sessions, not only to resume them.

**Independent Test**: Seed a session, send `/sessions delete <target>`, assert
no deletion happened yet; press the Delete button and assert the harness
session is gone, the binding is removed, and the list no longer shows it.

**Acceptance Scenarios**:

1. **Given** a remembered listing of N sessions, **When** the human sends
   `/sessions delete <k>` for `1 <= k <= N`, **Then** the bot replies with the
   selected session's title and id and a confirmation keyboard, without
   deleting anything yet.
2. **Given** the confirmation prompt, **When** the person who asked presses
   Delete, **Then** the session is deleted in the harness, its bindings are
   removed, the confirmation message is replaced with the result, and the
   next `/sessions` no longer lists it.
3. **Given** the confirmation prompt, **When** Cancel is pressed, **Then** the
   session remains in the harness and in the list.
4. **Given** a session that is active in the current conversation, **When** it
   is deleted, **Then** the conversation has no active session and the next
   message starts a new one.
5. **Given** a session that another chat or an admin listing owns, **When** the
   admin opens `/sessions all` and deletes it by number/id/title, **Then** it
   is removed globally and any conversation active on it is cleared.
6. **Given** a session that no longer exists in the harness, **When** the
   human confirms deletion, **Then** the bot removes the stale binding and says
   the session was already gone.
7. **Given** `/sessions delete` with no target, **When** sent, **Then** the bot
   shows the usage form.
8. **Given** `/sessions remove` or `/sessions rm`, **When** sent with a target,
   **Then** they behave like `/sessions delete`.

---

### User Story 3 - Deletion respects ownership, busy state and stale controls (Priority: P2)

Deletion is destructive, so it follows the same rules as switching: a
non-admin can only delete sessions bound to their own conversation; a delete is
refused while the conversation or target session is running; buttons from an
older process or another conversation expire instead of acting.

**Why this priority**: Protects sessions from accidental or unauthorised
removal without adding a new admin role.

**Independent Test**: Attempt deletion as a non-admin against another chat's
session, during a run, with a stale button token, and from a different user
pressing the confirmation; assert each is refused and nothing is deleted.

**Acceptance Scenarios**:

1. **Given** a run is active or queued in this conversation, **When** delete is
   requested, **Then** the bot refuses, names `/abort`, and deletes nothing.
2. **Given** the target session is running in another conversation, **When**
   the admin tries to delete it, **Then** the bot refuses and deletes nothing.
3. **Given** a non-admin, **When** they try to resolve or delete a session
   bound to another conversation or marked unassigned, **Then** the bot
   refuses without disclosing the session.
4. **Given** another allowlisted member sees a delete confirmation button,
   **When** they press it, **Then** the bot refuses because only the requester
   may confirm.
5. **Given** a confirmation button whose token is unknown or expired, **When**
   pressed, **Then** the bot answers that the control has expired.
6. **Given** a callback from another chat/topic, **When** it carries this
   chat's token, **Then** the bot refuses as the wrong conversation.

---

### Edge Cases

- The bot restarts between the delete prompt and the button press: the token is
  gone, the button answers "This control has expired", and the session stays.
- Telegram's callback payload limit: the button carries a short token and the
  chat/thread ids, never the raw session id.
- A session bound to several conversations: deleting it removes every binding
  and clears every conversation active on it.
- A title matching several sessions: deletion reports the ambiguous numbered
  rows just like resume and does not prompt.
- An admin deletes an `unassigned` session (no binding): the harness session is
  deleted and there is nothing to remove from SQLite.
- An OpenCode or Pi delete fails with a harness error: the bot reports the
  error, leaves the bindings unchanged, and does not claim success.
- A stale numeric target after a delete: the remembered listing that contained
  the deleted session is discarded, so a bare number asks for `/sessions`
  again instead of pointing at a shifted row.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: On startup the bot MUST register its slash-command menu with
  Telegram for the default, all private chats and all group chats scopes, the
  same scopes the native Hermes bot uses.
- **FR-002**: The registered menu MUST contain every canonical command the bot
  implements (`start`, `help`, `id`, `new`, `sessions`, `resume`, `title`,
  `abort`, `status`, `context`, `model`, `agent`, `tts`, `trigger`) exactly
  once, with a short human description; aliases (`switch`) MUST NOT duplicate
  rows.
- **FR-003**: Command names MUST be valid Telegram command names
  (`[a-z0-9_]{1,32}`) and descriptions MUST be at most 256 characters and
  contain no Unicode dash characters.
- **FR-004**: A failure while registering the menu MUST be logged and MUST NOT
  prevent startup, polling or command handling.
- **FR-005**: `/sessions delete <target>` (aliases `remove`, `rm`) MUST resolve
  `<target>` against the same visible list and with the same rules as resume:
  displayed number, exact id, unique six-character suffix, exact or unique
  title, and `all` for the admin.
- **FR-006**: `/sessions delete` without a target MUST show usage; an
  ambiguous target MUST list the matching numbered rows and MUST NOT prompt.
- **FR-007**: The delete command MUST NOT delete on the first message. It MUST
  send a confirmation prompt naming the session title and short id, with a
  Delete button and a Cancel button.
- **FR-008**: Only the user who asked for the deletion MUST be able to confirm
  it; another user pressing the button MUST be refused and nothing deleted.
- **FR-009**: The confirmation callback MUST verify the chat/topic, the token
  kind and the requester, and MUST expire cleanly when the token is unknown.
- **FR-010**: Before deleting, the bot MUST refuse when this conversation has a
  run or queue, or when the target session is the active run in any
  conversation; the refusal MUST name `/abort`.
- **FR-011**: Non-admins MUST only be able to delete a session bound to their
  own `(chat_id, thread_id)` and MUST be refused when the session is also bound
  to another chat; the ownership check MUST happen before any harness call and
  MUST not disclose another conversation's session.
- **FR-012**: On confirmed deletion the backend MUST delete the session (and
  child sessions where the harness supports it for OpenCode) and the store
  MUST remove every `session_bindings` row for that session id, clear every
  conversation whose `active_session_id` matches it, and cancel pending
  interactions for it.
- **FR-013**: If the harness reports the session already gone, the bot MUST
  still clean the stale bindings and say the session was already gone rather
  than reporting an error.
- **FR-014**: If the harness delete fails with a harness error, the bot MUST
  keep the bindings and report the error without claiming deletion.
- **FR-015**: After a successful delete the bot MUST discard any remembered
  listing that contained the session, refresh the pinned dashboard when the
  current conversation was active on it, and confirm the deleted title/id.
- **FR-016**: Both backends MUST implement session deletion through the shared
  backend protocol: OpenCode via `DELETE /api/session/{id}` and Pi by closing
  any cached child process and removing the session file; `delete_session`
  MUST return `False` when the session was already absent.
- **FR-017**: `/help`, `README.md`, `CHANGELOG.md`, `docs/sessions.md` and the
  feature contract MUST document the menu and the delete forms.
- **FR-018**: All behaviour MUST be covered by offline tests (fakes only) and
  `make test` / `make lint` MUST pass.

### Key Entities

- **Command menu entry**: canonical command name and description published to
  Telegram per scope.
- **Delete confirmation token**: short in-memory handle for one pending delete,
  carrying the session id, requester id and title; expires on restart.
- **Session binding**: the SQLite row linking a conversation to a harness
  session id; deleting a session removes every row for that id.
- **Harness session**: an OpenCode session id or Pi JSONL file removed by the
  backend `delete_session`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: After a bot restart, all 14 canonical commands are published to
  Telegram with descriptions, and typing `/` in a private chat or group shows
  the command popover without any BotFather edit.
- **SC-002**: A human can delete a listed session in two messages (the delete
  command and the confirmation button) and `/sessions` no longer shows it on
  the next call.
- **SC-003**: 100% of delete attempts by a non-admin against another
  conversation, another user pressing a confirmation, or while busy are
  refused and delete zero sessions, covered by automated tests.
- **SC-004**: The full offline suite passes with no network, token or live
  harness, and a menu-registration failure leaves the bot healthy.
- **SC-005**: Both backends remove a session through the same Telegram command
  with no backend-specific branch in the Telegram layer.

## Assumptions

- The canonical command list is the one the bot already handles in
  `app/telegram/app.py`; `/switch` remains an alias of `/sessions` and is not
  given a menu row of its own.
- The command menu is set by the bot itself (`setMyCommands`) rather than
  BotFather, so the repository and a redeploy are the source of truth.
- Deletion is permanent in the harness and cannot be undone by the bot; the
  user explicitly requested removal, and the confirmation step is the guard.
- A delete confirmation token lives in memory like the existing switch/model
  tokens and expires on restart or when replaced by the button's callback.
- The native Hermes `/sessions` list shape and numbering already implemented in
  0.4.0/0.4.1 stay unchanged; only the removal form and the menu registration
  are added.
