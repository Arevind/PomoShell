import asyncio

from focusflow.app import PomoShell


def test_tutor_query_snapshots_sqlite_context_before_background_work(tmp_path):
    async def exercise() -> None:
        app = PomoShell(database=tmp_path / "pomo.db")
        app.assistant.stream = lambda *args, **kwargs: iter(("Local response",))  # type: ignore[method-assign]
        async with app.run_test() as pilot:
            await pilot.pause()
            app.tasks.add("Selected task")
            app.refresh_tasks()
            query = app.query_one("#tutor-query")
            query.value = "start the timer"
            app.submit_tutor_query()
            await app.workers.wait_for_complete()
            assert app.tutor_memory.turns == [("start the timer", "Local response")]

    asyncio.run(exercise())
