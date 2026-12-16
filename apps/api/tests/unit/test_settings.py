"""Settings must never reveal a secret when printed or logged."""

from tracevault.core.settings import Settings, find_env_file


def test_secrets_are_hidden_in_repr_and_str():
    settings = Settings(qdrant_api_key="super-secret-1", _env_file=None)
    assert "super-secret-1" not in repr(settings) + str(settings)
    assert settings.qdrant_api_key.get_secret_value() == "super-secret-1"


def test_values_come_from_an_env_file(tmp_path, monkeypatch):
    # Real environment variables win over the file (CI sets some), so clear them here.
    monkeypatch.delenv("QDRANT_API_KEY", raising=False)
    monkeypatch.delenv("LOCAL_EMBEDDING_MODEL", raising=False)
    env = tmp_path / ".env"
    env.write_text("QDRANT_API_KEY=from-file\nUNRELATED=1\nLOCAL_EMBEDDING_MODEL=other-model\n")
    settings = Settings(_env_file=env)
    assert settings.qdrant_api_key.get_secret_value() == "from-file"
    assert settings.local_embedding_model == "other-model"


def test_the_env_file_is_found_from_a_nested_folder(tmp_path):
    (tmp_path / ".env").write_text("QDRANT_API_KEY=x\n")
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    assert find_env_file(nested) == tmp_path / ".env"
