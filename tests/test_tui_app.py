"""Phase 1 Textual prototype: layout, keys, modals, resize. Skipped when the 'tui' extra is absent."""
import asyncio

import pytest

pytest.importorskip("textual")
from agent.tui_app.app import ApprovalModal, Composer, OmniApp, Picker  # noqa: E402


def run(coro_fn, size=(80, 24)):
    async def go():
        app = OmniApp()
        async with app.run_test(size=size) as pilot:
            await coro_fn(app, pilot)
    asyncio.run(go())


def test_layout_has_all_regions_at_80x24():
    async def check(app, pilot):
        for sel in ("#sidebar", "#transcript", "#composer", "#status"):
            assert app.query_one(sel).region.area > 0, sel
        assert app.focused is app.query_one(Composer)
    run(check)


def test_f2_toggles_sidebar():
    async def check(app, pilot):
        await pilot.press("f2")
        assert app.query_one("#sidebar").has_class("hidden")
        await pilot.press("f2")
        assert not app.query_one("#sidebar").has_class("hidden")
    run(check)


def test_enter_submits_and_clears_composer():
    async def check(app, pilot):
        before = len(app.query(".msg"))
        await pilot.press(*"hello", "enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert len(app.query(".msg")) == before + 3  # you, reply, result
        assert app.query_one(Composer).text == ""
    run(check)


def test_enter_on_empty_composer_does_nothing():
    async def check(app, pilot):
        before = len(app.query(".msg"))
        await pilot.press("enter")
        assert len(app.query(".msg")) == before
    run(check)


def test_pickers_open_and_escape_closes():
    async def check(app, pilot):
        for key in ("ctrl+s", "f5"):
            await pilot.press(key)
            assert isinstance(app.screen, Picker)
            await pilot.press("escape")
            assert not isinstance(app.screen, Picker)
    run(check)


def test_approval_escape_never_approves():
    results = []

    async def check(app, pilot):
        for key in ("escape", "y", "n"):
            app.push_screen(ApprovalModal(), results.append)
            await pilot.pause()
            await pilot.press(key)
            await pilot.pause()
    run(check)
    assert results == [False, True, False]


def test_small_and_large_sizes_render():
    async def check(app, pilot):
        assert app.query_one("#composer").region.area > 0
    for size in ((60, 20), (200, 60)):
        run(check, size)


def test_narrow_terminal_hides_sidebar_and_f2_opens_it():
    async def check(app, pilot):
        side = app.query_one("#sidebar")
        assert side.region.area == 0
        assert app.query_one("#transcript").region.width >= 38
        await pilot.press("f2")
        await pilot.pause()
        assert side.region.area > 0
    run(check, (40, 12))


def test_user_text_is_not_parsed_as_markup():
    async def check(app, pilot):
        await pilot.press(*"[bold]x[/", "enter")
        await pilot.pause()
        msgs = list(app.query(".msg.user"))
        assert "[bold]x[/" in msgs[-1].plain
    run(check)


def test_sidebar_shows_session_state_text():
    async def check(app, pilot):
        texts = [str(w.render()) for w in app.query("#sidebar Label")]
        assert any("[running]" in t for t in texts), texts
    run(check)


def test_unicode_input_round_trips():
    async def check(app, pilot):
        app.post_message(Composer.Submitted("héllo ✓ 日本 🚀"))
        await pilot.pause()
        assert "héllo ✓ 日本 🚀" in list(app.query(".msg.user"))[-1].plain
    run(check)


# --- Phase 2: shell on a fake backend ---
from agent.tui_app.service import FakeBackend  # noqa: E402


def run_with(backend, coro_fn):
    async def go():
        app = OmniApp(backend)
        async with app.run_test(size=(100, 30)) as pilot:
            await coro_fn(app, pilot)
    asyncio.run(go())


async def send(app, pilot, text):
    app.post_message(Composer.Submitted(text))
    await pilot.pause()


def last_text(app):
    return list(app.query(".msg"))[-1].plain


def test_slash_names_match_classic_tui():
    from agent.tui import COMMANDS
    assert set(COMMANDS) <= set(OmniApp.SLASH)  # every classic command still works (plus new ones)


def test_mode_model_chat_commands_change_backend_and_status():
    b = FakeBackend()

    async def check(app, pilot):
        await send(app, pilot, "/mode auto")
        await send(app, pilot, "/model qwen3:1.7b")
        await send(app, pilot, "/chat")
        status = str(app.query_one("#status").render())
        assert "AUTO" in status and "qwen3:1.7b" in status and "chat" in status
    run_with(b, check)
    assert (b.mode, b.model, b.chat) == ("auto", "qwen3:1.7b", True)


def test_bad_mode_is_rejected():
    b = FakeBackend()

    async def check(app, pilot):
        await send(app, pilot, "/mode yolo")
    run_with(b, check)
    assert b.mode == "ask"


def test_unknown_and_unwired_commands_say_so():
    async def check(app, pilot):
        await send(app, pilot, "/nope")
        assert "unknown command" in last_text(app)
        await send(app, pilot, "/gui")
        assert "not wired" in last_text(app)
    run_with(FakeBackend(), check)


def test_prompt_goes_through_backend():
    calls = []

    class Spy(FakeBackend):
        def run(self, text, emit):
            from agent.tui_app.service import note
            calls.append(text)
            emit(note("assistant.final", "spy reply"))

    async def check(app, pilot):
        await send(app, pilot, "fix it")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert last_text(app).endswith("spy reply")
    run_with(Spy(), check)
    assert calls == ["fix it"]


def test_clear_and_verbose():
    async def check(app, pilot):
        await send(app, pilot, "/verbose")
        assert app.screen.has_class("quiet")
        assert all(t.region.area == 0 for t in app.query(".msg.tool"))
        await send(app, pilot, "/clear")
        assert len(app.query(".msg")) == 0
    run_with(FakeBackend(), check)


def test_model_picker_sets_backend_model():
    b = FakeBackend()

    async def check(app, pilot):
        await pilot.press("f5")
        await pilot.pause()
        await pilot.press("down", "enter")
        await pilot.pause()
    run_with(b, check)
    assert b.model == b.models[1]


def test_cli_textual_flag_falls_back_without_textual(monkeypatch):
    import builtins
    import agent.cli as cli
    import agent.tui as classic
    real_import = builtins.__import__

    def no_textual(name, *a, **kw):
        if name.startswith("agent.tui_app"):
            raise ImportError("no textual")
        return real_import(name, *a, **kw)
    monkeypatch.setattr(builtins, "__import__", no_textual)
    monkeypatch.setattr(classic, "main", lambda args: 7)
    assert cli.main(["tui", "--textual"]) == 7


def test_cli_textual_flag_opens_textual_app(monkeypatch):
    import agent.cli as cli
    import agent.tui_app.app as tapp
    monkeypatch.setattr(tapp, "main", lambda args: 5)
    assert cli.main(["tui", "--textual"]) == 5
