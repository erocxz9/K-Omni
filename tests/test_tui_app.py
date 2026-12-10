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
        await pilot.pause()
        assert len(app.query(".msg")) == before + 2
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
        assert "[bold]x[/" in str(msgs[-1].render())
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
        assert "héllo ✓ 日本 🚀" in str(list(app.query(".msg.user"))[-1].render())
    run(check)
