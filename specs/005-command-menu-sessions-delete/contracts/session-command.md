# Contract: `/sessions` delete surface

Extends `specs/004-sessions-browse-resume/contracts/session-command.md`.

## Grammar additions

```text
/sessions delete <n|id|suffix|title>   prompt to delete one session
/sessions remove <n|id|suffix|title>   alias of delete
/sessions rm <n|id|suffix|title>       alias of delete
/sessions all delete <target>          admin: resolve against all-chats listing
/sessions delete all <target>          same
```

Resolution of `<target>` is unchanged: displayed number from the remembered
listing, exact id, unique suffix >= 6 characters, exact or unique title.
Ambiguous targets list matching numbered rows and do not prompt.

## Confirmation

First command reply:

```text
Delete session "<title>" (<short id>)?
This deletes the session and removes it from every chat. It cannot be undone.
```

Keyboard:

- `🗑 Delete` -> callback `x:<chat_id>:<thread_id>:<token>:1`
- `Cancel` -> callback `x:<chat_id>:<thread_id>:<token>:0`

Only the user who sent the delete command may confirm. Another allowlisted
user pressing a button gets a callback answer refusing it and the prompt stays
usable for the requester.

## Replies

| Outcome | Text |
|---|---|
| Usage without target | `Usage: /sessions delete <number|id|title>` |
| Delete confirmed | `🗑 Deleted session "<title>" (<short id>).` |
| Delete confirmed, current active | same + `\nThis conversation will start a new session on the next message.` |
| Already gone | `🗑 Session "<title>" (<short id>) was already gone; removed from the list.` |
| Cancelled | `Deletion cancelled.` |
| Busy/active run | `A run is still in progress. Wait for it to finish or /abort, then delete.` |
| Non-admin, bound elsewhere | `That session is also bound to another chat. Ask the operator to delete it.` |
| Wrong user | callback answer `Only the person who asked can confirm.` |
| Wrong conversation | callback answer `Wrong conversation.` |
| Expired token | callback answer `This control has expired.` |
| Harness failure | callback answer with `HarnessError.user_message`; prompt unchanged |

## Guarantees

- Nothing is deleted before confirmation.
- Non-admins can only resolve/delete bindings in their own `(chat_id, thread_id)`
  and are refused when the session is also bound to another chat (global
  binding removal stays an admin action).
- Busy check runs before the prompt and again at confirmation.
- Deleting clears all bindings for that session id and every conversation
  active_session_id pointing at it; turns remain for audit.
- Remembered listings containing the session are discarded.
- Backend protocol: `delete_session(ref) -> bool`, True when removed, False
  when already absent; HarnessError propagates on failures.
