# Tasks: Slash command menu and session removal

**Input**: `specs/005-command-menu-sessions-delete/spec.md`, `plan.md`
**Tests**: required for every behaviour (constitution II).

## Phase 1 — Setup

- [x] T001 [P] Add `tests/unit/test_commands.py` for menu command names,
      uniqueness, length and dash rules (FR-002, FR-003).
- [x] T002 [P] Add `tests/integration/test_command_menu.py` for startup
      registration scopes, payload and failure tolerance (FR-001, FR-004).
- [x] T003 [P] Add delete parser/footer tests in `tests/unit/test_sessions.py`
      (FR-005, FR-006, FR-017).
- [x] T004 [P] Add store deletion tests in `tests/unit/test_store.py` for
      removing all bindings, clearing active pointers and keeping turns
      (FR-012).

## Phase 2 — Foundational: backend deletion

- [x] T005 [US2] Add `delete_session(ref)` to `Backend` protocol in
      `app/backends/base.py` (FR-016).
- [x] T006 [US2] Add `OpenCodeClient.delete_session()` using
      `DELETE /api/session/{id}` and 204/404 mapping in
      `app/backends/opencode/client.py`; add contract tests (FR-016).
- [x] T007 [US2] Implement `OpenCodeBackend.delete_session()` mapping
      `SessionGone` to `False` in `app/backends/opencode/backend.py` (FR-013,
      FR-016).
- [x] T008 [US2] Implement `PiBackend.delete_session()` closing any cached
      child and unlinking the session file in `app/backends/pi/backend.py`;
      add unit tests (FR-016).
- [x] T009 [US2] Add `Store.delete_session_bindings()` in `app/store.py`
      (FR-012).
- [x] T010 [P] [US2] Add DELETE handler in `tests/fakes/opencode.py` and
      backend-protocol delete parity test in
      `tests/contract/test_backend_protocol.py` (FR-016).

## Phase 3 — Command menu (US1)

- [x] T011 [US1] Add `MENU` + `menu_commands()` to
      `app/telegram/commands.py` and update `HELP` (FR-002, FR-003, FR-017).
- [x] T012 [US1] Register the command menu in `BotApp.on_startup` for default,
      private and group scopes, non-fatal on failure (FR-001, FR-004).

## Phase 4 — `/sessions` delete (US2, US3)

- [x] T013 [US2] Extend `sessions.Args` with `delete`, parse `delete`/`remove`/`rm`
      in `app/telegram/sessions.py`, update listing footer (FR-005, FR-006,
      FR-017).
- [x] T014 [US2] Add confirmation keyboard helper in
      `app/telegram/keyboards.py` (FR-007).
- [x] T015 [US2] Refactor shared target resolution and add
      `_cmd_sessions` delete dispatch, `_delete_target` prompt and
      `_callback_delete` confirm/cancel in `app/telegram/app.py` (FR-005..FR-015).
- [x] T016 [US3] Enforce requester, chat/topic, busy, ownership and stale-token
      checks in `_callback_delete` (FR-008..FR-011).
- [x] T017 [US2] Add integration tests in
      `tests/integration/test_sessions_command.py` for prompt, confirm,
      cancel, active clear, gone session, admin unassigned, busy, non-admin,
      wrong user, wrong chat, stale token and usage (FR-005..FR-015).

## Phase 5 — Docs and convergence

- [x] T018 [P] Update `README.md`, `CHANGELOG.md`, `docs/sessions.md` and bump
      version to 0.5.0 in `pyproject.toml` (FR-017).
- [x] T019 Run `make test` and `make lint`; record verification in
      `specs/005-command-menu-sessions-delete/verification.md` (FR-018).
- [x] T020 Peer review the diff and address every finding; commit and push the
      feature branch.

## Traceability

| FR | Tasks |
|---|---|
| FR-001 | T002, T012 |
| FR-002 | T001, T011 |
| FR-003 | T001, T011 |
| FR-004 | T002, T012 |
| FR-005 | T003, T013, T015, T017 |
| FR-006 | T003, T013, T015, T017 |
| FR-007 | T014, T015, T017 |
| FR-008 | T016, T017 |
| FR-009 | T016, T017 |
| FR-010 | T015, T016, T017 |
| FR-011 | T015, T016, T017 |
| FR-012 | T004, T009, T015, T017 |
| FR-013 | T007, T015, T017 |
| FR-014 | T015, T017 |
| FR-015 | T015, T017 |
| FR-016 | T005, T006, T007, T008, T010 |
| FR-017 | T011, T013, T018 |
| FR-018 | T019, T020 |
