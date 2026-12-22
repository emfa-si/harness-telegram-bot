# Data Model: Slash command menu and session removal

No SQLite schema migration. Existing tables are used with new operations.

## Command menu entry (in memory)

| Field | Rule |
|---|---|
| `name` | lowercase `[a-z0-9_]{1,32}`, canonical command without slash |
| `description` | 1..256 chars, no Unicode dash characters |
| scope | default, all private chats, all group chats |

## Delete confirmation token (in memory)

Stored in `BotApp._choices` under a short token `cN`:

| Field | Meaning |
|---|---|
| kind | `"x"` for delete confirmation |
| session_id | harness session id to delete |
| requester_id | Telegram user id that issued the command |
| title | display title captured for the prompt |

Callback data shape: `x:<chat_id>:<thread_id>:<token>:<1|0>`; the decision
segment is `1` for Delete and `0` for Cancel. Tokens are process-local and
expire on restart or when consumed.

## Session binding (existing table)

`session_bindings(chat_id, thread_id, session_id, title, bound_by, bound_at,
active)` with unique `(chat_id, thread_id, session_id)`.

New operation `Store.delete_session_bindings(session_id) -> int`:

- deletes every row where `session_id` matches;
- updates every `conversations` row whose `active_session_id` equals
  `session_id` to `active_session_id = NULL` and refreshes `updated_at`;
- returns the number of deleted binding rows;
- leaves `turns` and `participants` untouched for audit.

## Harness session

- OpenCode: server side session id; `DELETE /api/session/{id}` removes it and
  child sessions; 204 on success, 404 when absent.
- Pi: path to a JSONL file under `PI_SESSION_DIR`; deletion closes any cached
  child process and removes the file; absent file is not an error.

## State transitions for delete

1. `/sessions delete <target>` -> resolve against visible entries -> no state
   change, confirmation prompt stored.
2. Cancel or expired token -> no state change.
3. Confirm (requester, same chat/topic, not busy, ownership for non-admin) ->
   backend `delete_session` -> if True or False (gone): remove bindings, clear
   active pointers, cancel pending interactions for the session, forget
   listings containing the id, refresh dashboard when current conversation was
   active.
4. Harness error -> nothing changed; bindings remain; error reported.
