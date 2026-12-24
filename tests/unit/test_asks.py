from __future__ import annotations

from app.store import Store


def _create(store: Store, token: str = "tok1", request_id: str = "c53-test") -> None:
    store.create_ask(
        token=token,
        request_id=request_id,
        issue="53",
        link="https://github.com/emfa-si/tasks/issues/53",
        chat_id=111,
        thread_id=0,
        text="#53 needs your OK: do the thing",
    )
    store.mark_ask_sent(token, 500)


def test_create_ask_is_idempotent_per_request_id(store: Store) -> None:
    first, created = store.create_ask(
        token="tok1",
        request_id="c53-test",
        issue="53",
        link="https://github.com/emfa-si/tasks/issues/53",
        chat_id=111,
        thread_id=0,
        text="#53 needs your OK: do the thing",
    )
    assert created is True
    assert first.status == "sending"
    second, created_again = store.create_ask(
        token="tok2",
        request_id="c53-test",
        issue="53",
        link="https://github.com/emfa-si/tasks/issues/53",
        chat_id=111,
        thread_id=0,
        text="#53 needs your OK: do the thing",
    )
    assert created_again is False
    assert second.token == "tok1"


def test_send_failed_ask_can_be_retried(store: Store) -> None:
    store.create_ask(
        token="tok1",
        request_id="c53-test",
        issue="53",
        link="https://github.com/emfa-si/tasks/issues/53",
        chat_id=111,
        thread_id=0,
        text="#53 needs your OK: do the thing",
    )
    store.mark_ask_failed("tok1")
    retry, created = store.create_ask(
        token="tok2",
        request_id="c53-test",
        issue="53",
        link="https://github.com/emfa-si/tasks/issues/53",
        chat_id=111,
        thread_id=0,
        text="#53 needs your OK: do the thing",
    )
    assert created is True
    assert retry.token == "tok2"
    assert store.get_ask("tok1").status == "superseded"
    ask, reason = store.claim_ask("tok1", "ok", 111, 111)
    assert ask is None
    assert reason == "Request is not active"


def test_pending_ask_submissions_lists_decided_unsent(store: Store) -> None:
    _create(store)
    assert store.pending_ask_submissions() == []
    store.claim_ask("tok1", "ok", 111, 111)
    pending = store.pending_ask_submissions()
    assert [ask.token for ask in pending] == ["tok1"]
    store.mark_ask_submitted("tok1")
    assert store.pending_ask_submissions() == []


def test_first_claim_wins_and_second_is_already_resolved(store: Store) -> None:
    _create(store)
    ask, reason = store.claim_ask("tok1", "ok", 111, 111)
    assert reason is None
    assert ask is not None and ask.status == "approved" and ask.choice == "ok"
    assert ask.decided_by == 111 and ask.decided_at is not None
    again, reason = store.claim_ask("tok1", "no", 111, 111)
    assert again is None
    assert reason == "Already resolved"
    assert store.get_ask("tok1").status == "approved"


def test_claim_refuses_wrong_chat_and_unknown_token(store: Store) -> None:
    _create(store)
    ask, reason = store.claim_ask("tok1", "no", 222, 222)
    assert ask is None
    assert reason == "Request belongs to another chat"
    assert store.get_ask("tok1").status == "open"
    ask, reason = store.claim_ask("nope", "ok", 111, 111)
    assert ask is None
    assert reason == "Unknown request"


def test_claim_refuses_an_ask_still_sending(store: Store) -> None:
    store.create_ask(
        token="tok1",
        request_id="c53-test",
        issue="53",
        link="https://github.com/emfa-si/tasks/issues/53",
        chat_id=111,
        thread_id=0,
        text="#53 needs your OK: do the thing",
    )
    ask, reason = store.claim_ask("tok1", "ok", 111, 111)
    assert ask is None
    assert reason == "Request is not active"
