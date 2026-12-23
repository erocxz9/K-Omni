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
    assert results == ["no", "yes", "no"]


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


def test_sidebar_lists_sessions_with_status_icons():
    async def check(app, pilot):
        from textual.widgets import OptionList
        ol = app.query_one("#sessions", OptionList)
        texts = [str(ol.get_option_at_index(i).prompt) for i in range(ol.option_count)]
        assert any("Fix parser bug" in t and t.startswith("●") for t in texts), texts
        assert not app.query("#sidebar Label.changed")  # changed-files panel removed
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


def test_app_shortcuts_are_not_swallowed_by_the_input_box():
    from textual.widgets import TextArea
    taken = {k.strip() for b in TextArea.BINDINGS for k in b.key.split(",")}
    for b in OmniApp.BINDINGS:
        assert b.key not in taken or b.priority, f"{b.key} would be eaten while typing"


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


def test_chat_code_tabs_switch_backend_purpose():
    b = FakeBackend()

    async def check(app, pilot):
        from textual.widgets import Tabs
        tabs = app.query_one("#purpose", Tabs)
        tabs.active = "chat"
        await pilot.pause()
        assert b.chat
        await send(app, pilot, "/task")
        await pilot.pause()
        assert tabs.active == "code" and not b.chat
    run_with(b, check)


def test_opening_a_session_replays_its_transcript():
    async def check(app, pilot):
        app.open_session(app.session_items[1])
        await pilot.pause()
        texts = [m.plain for m in app.query(".msg")]
        assert texts[0].endswith("Add CLI flag") and "fake history" in texts[-1]
    run_with(FakeBackend(), check)


def test_ctrl_s_switcher_opens_chosen_session():
    async def check(app, pilot):
        await pilot.press("ctrl+s")
        await pilot.pause()
        await pilot.press("down", "enter")
        await pilot.pause()
        assert list(app.query(".msg"))[0].plain.endswith("Add CLI flag")
    run_with(FakeBackend(), check)


def test_settings_screen_sets_autonomy_from_core_policy():
    b = FakeBackend()

    async def check(app, pilot):
        from agent.tui_app.settings_screen import SettingsScreen, autonomy_text
        from textual.widgets import RadioButton, Static
        await pilot.press("f3")
        await pilot.pause()
        scr = app.screen
        assert isinstance(scr, SettingsScreen)
        scr.query_one("#mode-auto", RadioButton).value = True
        await pilot.pause()
        assert str(scr.query_one("#mode-rules", Static).render()) == autonomy_text("auto")
        scr.save()
        await pilot.pause()
    run_with(b, check)
    assert b.mode == "auto"


def test_autonomy_text_matches_policy():
    from agent.tui_app.settings_screen import autonomy_text
    assert "change files: asks you" in autonomy_text("ask")
    assert "change files: never" in autonomy_text("readonly")
    assert "change files: yes" in autonomy_text("auto")


def test_pet_moods_and_greeting():
    from agent.tui_app.pet import face, greeting, mood_for
    assert greeting(8) == "Good morning" and greeting(20) == "Good evening" and greeting(3).startswith("Hello")
    assert mood_for("done", False) == "done" and mood_for("error", False) == "error"
    assert mood_for("done", True) == "working" and face("idle", 0) != face("idle", 1)


def test_setup_checks_report_missing_folder_and_server(monkeypatch, tmp_path):
    import agent.providers as prov
    from agent.tui_app.pet import setup_checks
    monkeypatch.setattr(prov, "list_provider_models", lambda *a: (_ for _ in ()).throw(OSError("refused")))
    rows = setup_checks(FakeBackend(workspace=str(tmp_path / "nope")))
    assert [ok for ok, _ in rows] == [False, False] and "ollama serve" in rows[0][1]
    monkeypatch.setattr(prov, "list_provider_models", lambda *a: ["other:1"])
    rows = setup_checks(FakeBackend(model="m:1", workspace=str(tmp_path)))
    assert rows[1] == (False, "model m:1 missing — install with: ollama pull m:1") and rows[2][0]


def test_first_run_shows_pet_once(monkeypatch, tmp_path):
    monkeypatch.setenv("OMNI_CONFIG_DIR", str(tmp_path))
    from agent.tui_app import prefs
    from agent.tui_app.pet import PetWelcome

    async def go(expect):
        app = OmniApp(FakeBackend(), demo=True, persist=True)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            assert isinstance(app.screen, PetWelcome) is expect
    asyncio.run(go(True))
    assert prefs.load().welcomed
    asyncio.run(go(False))


def test_rank_models_by_need_uses_only_known_facts():
    from agent.tui_app.models import GB, rank
    infos = [{"name": "big", "size_bytes": 5 * GB}, {"name": "small", "size_bytes": 1 * GB},
             {"name": "mid", "size_bytes": 2 * GB, "pass_rate": 0.8, "sec_per_task": 60.0},
             {"name": "huge", "size_bytes": 20 * GB}]
    ram = 8 * GB
    names = lambda g: [n for n, _ in rank(infos, g, ram)]
    assert "huge" not in names("best")                 # does not fit in RAM
    assert names("best")[0] == "mid"                   # measured pass rate beats size
    assert names("fastest")[0] == "mid"                # measured speed first, then smallest
    assert names("fastest")[1] == "small"
    reasons = dict(rank(infos, "balanced", ram))
    assert reasons["small"].endswith("not measured") and "pass 80%" in reasons["mid"]


def test_text_sent_while_busy_is_kept_in_composer():
    async def check(app, pilot):
        app.busy = True
        await send(app, pilot, "do the next thing")
        assert app.query_one(Composer).text == "do the next thing"
    run_with(FakeBackend(), check)


def test_tool_call_text_answer_is_not_shown_raw():
    class B(FakeBackend):
        def run(self, text, emit):
            from agent.tui_app.service import note
            emit(note("assistant.final", '{"name": "read_file", "arguments": {"path":"a.py"}} {"name": "x", "arguments": {}}'))

    async def check(app, pilot):
        await send(app, pilot, "v")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert "nothing was run" in last_text(app) and "read_file" not in last_text(app)
    run_with(B(), check)


def test_tool_lines_are_not_past_tense_before_approval():
    from agent.tui_app.app import present
    assert present("Edited calc.py") == "Edit calc.py" and present("Read a.py") == "Read a.py"
    assert present("Ran python -m pytest") == "Run python -m pytest"


def test_message_after_a_confirm_dialog_is_scrolled_into_view():
    # Kali live run: after /worktree merge the "merged ..." line was added below the visible area
    async def body(app, pilot):
        for i in range(40):
            app.say(f"line {i}")
        await pilot.pause()
        app.worktree("merge")
        await pilot.pause()
        await pilot.click("#merge")
        await pilot.pause()
        await pilot.pause()
        log = app.screen.query_one("#transcript")
        assert last_text(app).endswith("merged src/parser.py")
        assert log.scroll_y == log.max_scroll_y > 0
    run_with(FakeBackend(), body)


def test_a_task_that_ends_while_the_app_closes_does_not_crash_it():
    async def check(app, pilot):
        await app.screen_stack[0].query_one("#sessions").remove()       # closing: the widgets are already gone
        app._finished()
    run_with(FakeBackend(), check)
