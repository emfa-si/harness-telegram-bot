from __future__ import annotations

import re

from app.telegram import commands, keyboards

DASHES = re.compile("[\u2012\u2013\u2014\u2015\u2212]")


def test_menu_lists_every_canonical_command_once() -> None:
    names = [name for name, _ in commands.menu_commands()]
    assert names == [
        "help",
        "new",
        "sessions",
        "resume",
        "title",
        "status",
        "context",
        "model",
        "agent",
        "abort",
        "tts",
        "trigger",
        "id",
        "start",
    ]
    assert len(names) == len(set(names))
    assert "switch" not in names


def test_menu_names_and_descriptions_fit_telegram_limits() -> None:
    for name, description in commands.menu_commands():
        assert re.fullmatch(r"[a-z0-9_]{1,32}", name), name
        assert 1 <= len(description) <= 256, name
        assert not DASHES.search(description), name


def test_help_mentions_session_delete() -> None:
    text = commands.help_text("bot")
    assert "/sessions" in text
    assert "delete" in text


def test_delete_callback_data_fits_telegram_limit() -> None:
    keyboard = keyboards.delete_session_keyboard(-1001234567890, 9999999999, "c9999")
    for button in keyboard.inline_keyboard[0]:
        assert len(button.callback_data.encode("utf-8")) <= 64
