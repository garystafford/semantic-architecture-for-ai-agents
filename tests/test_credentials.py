from demo.credentials import api_key


def test_server_credential_source(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text('OTHER=ignore\nexport OPENAI_API_KEY="fixture" # test\n')
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("ESI_OPENAI_ENV_FILE", str(env))
    assert api_key() == "fixture"
    monkeypatch.setenv("OPENAI_API_KEY", "explicit")
    assert api_key() == "explicit"


def test_missing_or_invalid_key_file_disables_questions(monkeypatch, tmp_path):
    path = tmp_path / "analyst.env"
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("ESI_OPENAI_ENV_FILE", str(path))
    assert api_key() is None
    path.write_text('OPENAI_API_KEY="unterminated')
    assert api_key() is None
