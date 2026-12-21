# Contract: Telegram command menu

## Registration

On startup, after `get_me`, the bot calls:

```text
setMyCommands(commands, scope=BotCommandScopeDefault())
setMyCommands(commands, scope=BotCommandScopeAllPrivateChats())
setMyCommands(commands, scope=BotCommandScopeAllGroupChats())
```

Each command is `BotCommand(name, description)`. A failure in any scope is
logged and does not prevent startup.

## Canonical commands

| Command | Description |
|---|---|
| start | Show the help card |
| help | Show the help card |
| new | Start a fresh session in this conversation |
| sessions | Browse, resume or remove previous sessions |
| resume | Resume a session by number, id or title |
| title | Show or set the current session's name |
| status | Show session, model and queue info |
| context | Show context usage, model and cost |
| model | Pick the model for this conversation |
| agent | Pick the agent mode |
| abort | Stop the run that is in progress |
| tts | Audio replies: off, all or auto |
| trigger | Set this chat to mention or all |
| id | Show your id and this chat id |

## Guarantees

- Names are lowercase `[a-z0-9_]{1,32}` and unique.
- Descriptions are 1..256 characters and contain no Unicode dash characters
  (fold to ASCII `-` if one is ever added).
- Aliases are not listed.
- The menu is registered again on every process start.
