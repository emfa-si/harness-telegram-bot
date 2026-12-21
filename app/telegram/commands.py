"""Command parsing and the copy the bot sends back."""

from __future__ import annotations

from app.telegram.types import Inbound

HELP = """\
OpenCode bot — how to work with me

Private chat: just write what you want done.
Group: mention me (@{username}) or reply to one of my messages. I ignore
conversation that is not addressed to me.

The two buttons below the input: model picker and context usage.

/new            start a fresh session in this conversation
/sessions       browse, resume or delete this chat's sessions
/resume         same as /sessions: list, or resume by number/id/title
/title          show or set the current session's name
/abort          stop the run that is in progress
/status         session, model, agent and queue depth
/context        context usage, model and cost
/model          pick the model for this conversation
/agent          pick the agent mode
/tts            audio replies: off|all|auto
/trigger        show or set mention|all for this chat
/id             show your numeric id and this chat id
/help           this card
"""

# Canonical commands published through setMyCommands on startup. Aliases such
# as /switch are deliberately omitted: one row per command, valid Telegram
# name, short description without Unicode dashes (BotFather rejects them).
MENU: tuple[tuple[str, str], ...] = (
    ("help", "Show the help card"),
    ("new", "Start a fresh session in this conversation"),
    ("sessions", "Browse, resume or remove previous sessions"),
    ("resume", "Resume a session by number, id or title"),
    ("title", "Show or set the current session's name"),
    ("status", "Show session, model and queue info"),
    ("context", "Show context usage, model and cost"),
    ("model", "Pick the model for this conversation"),
    ("agent", "Pick the agent mode"),
    ("abort", "Stop the run that is in progress"),
    ("tts", "Audio replies: off, all or auto"),
    ("trigger", "Set this chat to mention or all"),
    ("id", "Show your id and this chat id"),
    ("start", "Show the help card"),
)


def menu_commands() -> list[tuple[str, str]]:
    """Ordered ``(name, description)`` pairs for Telegram's command popup."""

    return list(MENU)


def parse(text: str) -> tuple[str, str]:
    """Return (command, argument) from ``/cmd@bot arg``."""

    if not text.startswith("/"):
        return "", text.strip()
    head, _, tail = text.partition(" ")
    name = head.split("@", 1)[0].lstrip("/").lower()
    return name, tail.strip()


def help_text(username: str) -> str:
    return HELP.format(username=username.lstrip("@"))


def id_text(message: Inbound) -> str:
    thread = f"\ntopic: {message.thread_id}" if message.thread_id else ""
    return f"your id: {message.user_id}\nchat id: {message.chat_id}{thread}"
