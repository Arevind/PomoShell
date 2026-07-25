from focusflow.app import PomoShell


def test_big_timer_is_a_multiline_dot_matrix_display():
    rendered = PomoShell.big_timer(25 * 60)
    assert "#f4d86b]█" in rendered
    assert rendered.count("\n") == 6
    assert "#8a4d00]█" in PomoShell.big_timer(25 * 60, light=True)


def test_focus_length_is_applied_and_persisted_from_focus_ui(tmp_path):
    import asyncio

    async def exercise() -> None:
        app = PomoShell(database=tmp_path / "pomo.db")
        async with app.run_test() as pilot:
            await pilot.pause()
            assert app.focused is not None and app.focused.id == "search"
            assert str(app.query_one("#timer-preset").value) == "25"
            app.query_one("#timer-preset").value = "50"
            app.query_one("#break-preset").value = "10"
            app.apply_timer_length()
            assert app.focus_minutes == 50
            assert app.break_minutes == 10
            assert app.timer.duration == 50 * 60
            assert app.repo.get_setting("timer.focus_minutes") == "50"
            assert app.repo.get_setting("timer.break_minutes") == "10"

    asyncio.run(exercise())
