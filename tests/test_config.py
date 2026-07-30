import os

import pytest

from services.config import load_dotenv, supported_language_codes


def test_load_dotenv_uses_existing_environment(monkeypatch, tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("SUMMERDAY_TEST_FILE=file\nSUMMERDAY_TEST_EXISTING=file\n")
    monkeypatch.delenv("SUMMERDAY_TEST_FILE", raising=False)
    monkeypatch.setenv("SUMMERDAY_TEST_EXISTING", "environment")

    load_dotenv(env_file)

    assert os.environ["SUMMERDAY_TEST_FILE"] == "file"
    assert os.environ["SUMMERDAY_TEST_EXISTING"] == "environment"


def test_supported_language_codes_are_configurable(monkeypatch) -> None:
    monkeypatch.setenv("SUMMERDAY_SUPPORTED_LANGUAGES", "en,fr")

    assert supported_language_codes() == ("en", "fr")


def test_supported_language_codes_reject_unknown_values(monkeypatch) -> None:
    monkeypatch.setenv("SUMMERDAY_SUPPORTED_LANGUAGES", "fr,de")

    with pytest.raises(RuntimeError, match="unsupported language codes: de"):
        supported_language_codes()
