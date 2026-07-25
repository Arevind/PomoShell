from typer.testing import CliRunner

from focusflow.cli import app


def test_cli_json_task_and_timer_contract(tmp_path):
    runner = CliRunner()
    database = str(tmp_path / "pomo.db")
    add = runner.invoke(app, ["--database", database, "--json", "add", "Write tests", "--project", "backend"])
    assert add.exit_code == 0
    assert '"ok": true' in add.stdout
    tasks = runner.invoke(app, ["--database", database, "tasks", "--json"])
    assert tasks.exit_code == 0
    assert "Write tests" in tasks.stdout
    started = runner.invoke(app, ["--database", database, "--json", "start", "1", "--minutes", "1"])
    assert started.exit_code == 0
    status = runner.invoke(app, ["--database", database, "status", "--tmux"])
    assert status.exit_code == 0
    assert "FOCUS" in status.stdout
