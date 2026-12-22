from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.telegram import commands
from app.telegram.app import BotApp


@pytest.fixture
def bot_app(settings, store, backend, runner, health, messenger) -> BotApp:
    app = BotApp(settings=settings, store=store, backend=backend, runner=runner, state=health)
    app.messenger = messenger
    return app


def fake_application(*, side_effect=None) -> SimpleNamespace:
    bot = SimpleNamespace(
        get_me=AsyncMock(return_value=SimpleNamespace(id=424242, username="oc3bot")),
        set_my_commands=AsyncMock(side_effect=side_effect),
    )
    return SimpleNamespace(bot=bot)


async def test_startup_registers_the_menu_for_default_private_and_group_scopes(bot_app) -> None:
    application = fake_application()
    await bot_app.on_startup(application)

    assert bot_app.bot_id == 424242
    assert bot_app.bot_username == "oc3bot"
    assert application.bot.set_my_commands.await_count == 3
    scopes = []
    for call in application.bot.set_my_commands.await_args_list:
        scope = call.kwargs["scope"]
        scopes.append(type(scope).__name__)
        commands_sent = call.args[0]
        assert [(item.command, item.description) for item in commands_sent] == commands.menu_commands()
    assert set(scopes) == {
        "BotCommandScopeDefault",
        "BotCommandScopeAllPrivateChats",
        "BotCommandScopeAllGroupChats",
    }


async def test_menu_failure_does_not_block_startup(bot_app, caplog) -> None:
    application = fake_application(side_effect=RuntimeError("Bot API hiccup"))
    with caplog.at_level("WARNING"):
        await bot_app.on_startup(application)

    assert bot_app.bot_id == 424242
    assert bot_app.bot_username == "oc3bot"
    assert bot_app.state.poller_alive is True
    assert application.bot.set_my_commands.await_count == 3
    assert any("command menu registration failed" in record.message for record in caplog.records)


def test_every_menu_command_has_a_handler() -> None:
    missing = [
        name for name, _ in commands.menu_commands() if not hasattr(BotApp, f"_cmd_{name}")
    ]
    assert missing == []
