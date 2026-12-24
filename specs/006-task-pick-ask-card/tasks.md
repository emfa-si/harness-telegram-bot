# Tasks: Task-pick ask card and attended continuation

**Input**: `specs/006-task-pick-ask-card/spec.md`, `plan.md`
**Tests**: required for every behaviour.

## Phase 1 — Storage and contract tests

- [x] T001 Add `asks` table (schema v8) and dataclass/methods in `app/store.py` (FR-003, FR-004).
- [x] T002 Add store tests in `tests/unit/test_asks.py`: idempotent create, sent/failed, first claim, second claim `Already resolved`, wrong chat, unknown token (FR-003, FR-004, FR-008).

## Phase 2 — Internal endpoint and card

- [x] T003 Add optional `ASK_CHAT_ID` setting in `app/config.py` (FR-001).
- [x] T004 Add `create_app(..., ask_handler)` and `POST /internal/ask` in `app/health.py` (FR-001, FR-008, FR-010).
- [x] T005 Add ask keyboards in `app/telegram/keyboards.py` (FR-002, FR-005).
- [x] T006 Implement `BotApp.create_ask_card` in `app/telegram/app.py` (FR-001, FR-002, FR-003, FR-008, FR-010).
- [x] T007 Wire the handler in `app/main.py` (FR-001).

## Phase 3 — Callback and continuation

- [x] T008 Implement `k:` callback dispatch, atomic claim, card edit and `_submit_ask_continuation` in `app/telegram/app.py` (FR-004, FR-005, FR-006, FR-007).
- [x] T009 Add integration tests in `tests/integration/test_task_pick_ask.py` for endpoint validation, card copy/buttons, idempotency, send failure, approve, reject, second tap, unauthorized, wrong chat, unknown token and continuation session path (FR-001..FR-010).
- [x] T010 Update `tests/unit/test_health.py` schema version to 8 (FR-003).

## Phase 4 — Docs and convergence

- [x] T011 Update `README.md`, `CHANGELOG.md`, bump version to 0.6.0 in `pyproject.toml`.
- [x] T012 Run `make test` and `make lint`; record in `specs/006-task-pick-ask-card/verification.md`.
- [x] T013 Peer review the diff and address every finding; commit and push the feature branch.

## Traceability

| FR | Tasks |
|---|---|
| FR-001 | T003, T004, T006, T007, T009 |
| FR-002 | T005, T006, T009 |
| FR-003 | T001, T002, T006, T010 |
| FR-004 | T001, T002, T008, T009 |
| FR-005 | T005, T008, T009 |
| FR-006 | T008, T009 |
| FR-007 | T005, T006, T008, T009 |
| FR-008 | T002, T004, T006, T009 |
| FR-009 | T011, deployment patch |
| FR-010 | T004, T006, T009 |
