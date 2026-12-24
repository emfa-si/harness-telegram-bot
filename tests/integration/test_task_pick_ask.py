from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest

from app.health import create_app
from app.telegram.app import BotApp
from tests.helpers import wait_for
from tests.telegram_factory import BOT_ID, BOT_USERNAME, callback_update


@pytest.fixture
def bot_app(settings, store, backend, runner, health, messenger) -> BotApp:
    app = BotApp(settings=settings, store=store, backend=backend, runner=runner, state=health)
    app.bot_id = BOT_ID
    app.bot_username = BOT_USERNAME
    app.messenger = messenger
    runner.set_messenger(messenger)
    runner.set_interaction_hook(app.on_interaction)
    return app


@pytest.fixture
def ask_client(settings, store, health, bot_app: BotApp):
    app = create_app(settings, store, health, ask_handler=bot_app.create_ask_card)
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://bot.internal",
    )


async def _ask(client: httpx.AsyncClient, **overrides):
    body = {
        "issue": 53,
        "request_id": "c53-test",
        "what": "create branch cron-v2-test from 07603c0",
        **overrides,
    }
    return await client.post("/internal/ask", json=body)


def _buttons(keyboard):
    return [[(button.text, button.callback_data, button.url) for button in row] for row in keyboard.inline_keyboard]


async def test_ask_endpoint_sends_one_english_card_with_three_buttons(
    ask_client, messenger, store
) -> None:
    async with ask_client as client:
        response = await _ask(client)
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "sent"
    assert payload["message_id"]
    assert set(payload) == {"status", "token", "message_id"}

    assert len(messenger.sent) == 1
    card = messenger.sent[0]
    assert card.chat_id == 111
    assert card.text == "#53 needs your OK: create branch cron-v2-test from 07603c0"
    assert "Reply here" not in card.text
    rows = _buttons(card.keyboard)
    assert rows[0][0][0] == "✅ Approve"
    assert rows[0][0][1] == f"k:{payload['token']}:ok"
    assert rows[0][1][0] == "❌ Reject"
    assert rows[0][1][1] == f"k:{payload['token']}:no"
    assert rows[1][0] == (
        "🔗 View on GitHub",
        None,
        "https://github.com/emfa-si/tasks/issues/53",
    )
    assert len(payload["token"]) <= 20
    assert store.get_ask(payload["token"]).status == "open"


async def test_ask_endpoint_is_idempotent_per_request_id(ask_client, messenger) -> None:
    async with ask_client as client:
        first = (await _ask(client)).json()
        second = (await _ask(client)).json()
    assert first["status"] == "sent"
    assert second["status"] == "pending"
    assert second["token"] == first["token"]
    assert second["message_id"] == first["message_id"]
    assert len(messenger.sent) == 1


async def test_ask_endpoint_refuses_reused_request_id_with_new_content(ask_client) -> None:
    async with ask_client as client:
        first = await _ask(client)
        assert first.status_code == 200
        conflict = await _ask(client, what="a different action")
    assert conflict.status_code == 409
    assert "different content" in conflict.json()["detail"]


async def test_ask_endpoint_rejects_invalid_input(ask_client, messenger) -> None:
    async with ask_client as client:
        assert (await _ask(client, issue=0)).status_code == 400
        assert (await _ask(client, issue="abc")).status_code == 400
        assert (await _ask(client, request_id="has space")).status_code == 400
        assert (await _ask(client, what="   ")).status_code == 400
        assert (await _ask(client, what="x" * 501)).status_code == 400
    assert messenger.sent == []


async def test_send_failure_is_502_and_can_be_retried(ask_client, messenger, store) -> None:
    original = messenger.send_text

    async def boom(*args, **kwargs):
        raise RuntimeError("telegram down")

    messenger.send_text = boom
    async with ask_client as client:
        failed = await _ask(client)
        assert failed.status_code == 502
        first = store.latest_ask_for_request("c53-test")
        assert first is not None and first.status == "send_failed"

        messenger.send_text = original
        retried = await _ask(client)
    assert retried.status_code == 200
    payload = retried.json()
    assert payload["status"] == "sent"
    assert payload["token"] != first.token
    assert len(messenger.sent) == 1


async def test_approve_edits_card_and_runs_attended_continuation(
    ask_client, bot_app, messenger, store, fake_server
) -> None:
    fake_server.sessions["ses_existing"] = {"id": "ses_existing"}
    store.touch_conversation(111, 0, "private", None)
    store.bind_session(111, 0, "ses_existing", None, 111)
    async with ask_client as client:
        payload = (await _ask(client)).json()
    token = payload["token"]

    await bot_app.on_callback(
        callback_update(
            f"k:{token}:ok",
            update_id=900,
            chat_id=111,
            chat_type="private",
            user_id=111,
            first_name="Javier",
            message_id=payload["message_id"],
        ),
        SimpleNamespace(bot=None),
    )
    await wait_for(lambda: len(fake_server.prompts) == 1)

    ask = store.get_ask(token)
    assert ask.status == "approved" and ask.choice == "ok" and ask.decided_by == 111
    assert any("✅ Approved" in text for _, text in messenger.callbacks)
    card_edit = next(edit for edit in messenger.edited if "Approved by Javier" in edit.text)
    assert card_edit.message_id == payload["message_id"]
    assert card_edit.text.startswith("#53 needs your OK: ")
    assert "✅ Approved by Javier — " in card_edit.text
    assert card_edit.text.endswith(" UTC")
    decided = _buttons(card_edit.keyboard)
    assert decided == [
        [("🔗 View on GitHub", None, "https://github.com/emfa-si/tasks/issues/53")]
    ]
    session_id, prompt, _metadata = fake_server.prompts[0]
    assert session_id == "ses_existing"
    assert prompt.splitlines()[-1] == "ok c53-test"


async def test_second_tap_answers_already_resolved_and_does_not_run_again(
    ask_client, bot_app, messenger, fake_server
) -> None:
    async with ask_client as client:
        payload = (await _ask(client)).json()
    token = payload["token"]
    common = dict(chat_id=111, chat_type="private", user_id=111, first_name="Javier", message_id=payload["message_id"])
    await bot_app.on_callback(callback_update(f"k:{token}:ok", update_id=901, **common), SimpleNamespace(bot=None))
    await wait_for(lambda: len(fake_server.prompts) == 1)

    await bot_app.on_callback(callback_update(f"k:{token}:no", update_id=902, **common), SimpleNamespace(bot=None))
    await wait_for(lambda: any("Already resolved" in text for _, text in messenger.callbacks))
    assert len(fake_server.prompts) == 1
    assert messenger.callbacks[-1][1] == "Already resolved"


async def test_reject_edits_card_and_runs_no_continuation(
    ask_client, bot_app, messenger, fake_server
) -> None:
    async with ask_client as client:
        payload = (await _ask(client)).json()
    token = payload["token"]
    await bot_app.on_callback(
        callback_update(
            f"k:{token}:no",
            update_id=903,
            chat_id=111,
            chat_type="private",
            user_id=111,
            first_name="Javier",
            message_id=payload["message_id"],
        ),
        SimpleNamespace(bot=None),
    )
    await wait_for(lambda: len(fake_server.prompts) == 1)
    card_edit = next(edit for edit in messenger.edited if "Rejected by Javier" in edit.text)
    assert "❌ Rejected by Javier — " in card_edit.text
    assert fake_server.prompts[0][1].splitlines()[-1] == "no c53-test"


async def test_unauthorized_user_and_wrong_chat_cannot_decide(
    ask_client, bot_app, messenger, store
) -> None:
    async with ask_client as client:
        payload = (await _ask(client)).json()
    token = payload["token"]
    await bot_app.on_callback(
        callback_update(
            f"k:{token}:ok",
            update_id=904,
            chat_id=999,
            chat_type="private",
            user_id=999,
            first_name="Stranger",
            message_id=payload["message_id"],
        ),
        SimpleNamespace(bot=None),
    )
    assert messenger.callbacks[-1][1] == "Not allowed."
    assert store.get_ask(token).status == "open"

    await bot_app.on_callback(
        callback_update(
            f"k:{token}:ok",
            update_id=905,
            chat_id=222,
            chat_type="private",
            user_id=222,
            first_name="Luis",
            message_id=payload["message_id"],
        ),
        SimpleNamespace(bot=None),
    )
    assert messenger.callbacks[-1][1] == "Request belongs to another chat"
    assert store.get_ask(token).status == "open"


async def test_unknown_token_and_invalid_choice_are_answered(
    bot_app, messenger
) -> None:
    common = dict(chat_id=111, chat_type="private", user_id=111, first_name="Javier")
    await bot_app.on_callback(callback_update("k:nope:ok", update_id=906, **common), SimpleNamespace(bot=None))
    assert messenger.callbacks[-1][1] == "Unknown request"
    await bot_app.on_callback(callback_update("k:nope:maybe", update_id=907, **common), SimpleNamespace(bot=None))
    assert messenger.callbacks[-1][1] == "Invalid request."


async def test_card_edit_failure_still_runs_continuation(
    ask_client, bot_app, messenger, fake_server, store
) -> None:
    async with ask_client as client:
        payload = (await _ask(client)).json()
    token = payload["token"]

    async def fail_edit(*args, **kwargs):
        raise RuntimeError("telegram edit failed")

    messenger.edit_text = fail_edit
    await bot_app.on_callback(
        callback_update(
            f"k:{token}:ok",
            update_id=908,
            chat_id=111,
            chat_type="private",
            user_id=111,
            first_name="Javier",
            message_id=payload["message_id"],
        ),
        SimpleNamespace(bot=None),
    )
    await wait_for(lambda: len(fake_server.prompts) == 1)
    ask = store.get_ask(token)
    assert ask.status == "approved" and ask.submitted_at is not None
    assert fake_server.prompts[0][1].splitlines()[-1] == "ok c53-test"


async def test_pending_ask_is_resumed_once_on_startup(
    ask_client, bot_app, fake_server, store
) -> None:
    async with ask_client as client:
        payload = (await _ask(client)).json()
    token = payload["token"]
    store.claim_ask(token, "no", 111, 111)

    await bot_app.resume_pending_asks()
    await wait_for(lambda: len(fake_server.prompts) == 1)
    assert store.get_ask(token).submitted_at is not None
    assert fake_server.prompts[0][1].splitlines()[-1] == "no c53-test"

    await bot_app.resume_pending_asks()
    await wait_for(lambda: len(fake_server.prompts) == 1)
    assert len(fake_server.prompts) == 1
