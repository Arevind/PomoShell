from focusflow.assistant import StudyAssistantService


def test_assistant_accepts_explicit_project_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    env_file = tmp_path / ".env.local"
    env_file.write_text("OPENAI_API_KEY=sk-test-not-a-real-key\n", encoding="utf-8")
    service = StudyAssistantService(env_file)
    assert service.ready


def test_placeholder_is_not_treated_as_a_key(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    env_file = tmp_path / ".env.local"
    env_file.write_text("OPENAI_API_KEY=your_openai_api_key_here\n", encoding="utf-8")
    assert not StudyAssistantService(env_file).ready
