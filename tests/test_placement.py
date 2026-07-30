import sqlite3

import httpx
import pytest

from services.api import learners
from services.api.learners import (
    BASE_SCHEMA,
    MIGRATION_1,
    MIGRATION_2,
    MIGRATION_3,
    SCHEMA_VERSION,
    complete_placement_session,
    create_profile,
    list_profiles,
    record_placement_response,
    start_placement_session,
)
from services.api.main import app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_manual_placement_keeps_retake_history_and_language_scores(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("SUMMERDAY_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(learners, "_timestamp", lambda: "2026-07-30T12:00:00+00:00")

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        profile = (await client.post("/api/profiles", json={"display_name": "Alex"})).json()
        french = await client.post(
            f"/api/profiles/{profile['id']}/placements/manual",
            json={"language_code": "fr", "vocabulary_ability": 35, "ability_confidence": 0.4},
        )
        english = await client.post(
            f"/api/profiles/{profile['id']}/placements/manual",
            json={"language_code": "en", "vocabulary_ability": 70, "ability_confidence": 0.8},
        )
        retake = await client.post(
            f"/api/profiles/{profile['id']}/placements/manual",
            json={"language_code": "fr", "vocabulary_ability": 50, "ability_confidence": 0.6},
        )
        history = await client.get(f"/api/profiles/{profile['id']}/placements")

    assert french.status_code == english.status_code == retake.status_code == 201
    assert french.json()["display_cefr"] == "A2"
    assert english.json()["display_cefr"] == "B2"
    assert retake.json()["answered_items"] == 0
    assert [result["language_code"] for result in history.json()] == ["fr", "en", "fr"]
    connection = sqlite3.connect(tmp_path / "learners.sqlite3")
    try:
        assert connection.execute(
            "SELECT language_code, vocabulary_ability, display_cefr FROM learner_language_profiles ORDER BY language_code"
        ).fetchall() == [("en", 70.0, "B2"), ("fr", 50.0, "B1")]
        assert connection.execute("SELECT COUNT(*) FROM placement_sessions").fetchone() == (3,)
        assert connection.execute("SELECT COUNT(*) FROM placement_results").fetchone() == (3,)
    finally:
        connection.close()


def test_placement_session_records_item_evidence(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("SUMMERDAY_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(learners, "_timestamp", lambda: "2026-07-30T12:00:00+00:00")
    profile = create_profile("Alex")
    session_id = start_placement_session(profile.id, "fr", "fixture", "1")
    assert session_id is not None

    assert record_placement_response(session_id, "item-1", "bonjour", True, 20, response_time_ms=1200)
    result = complete_placement_session(session_id, 25, 0.7)

    assert result is not None
    assert result.answered_items == 1
    with pytest.raises(ValueError, match="already complete"):
        record_placement_response(session_id, "item-2", "au revoir", False)
    connection = sqlite3.connect(tmp_path / "learners.sqlite3")
    try:
        assert connection.execute(
            "SELECT provider_item_id, response, correct, item_difficulty, response_time_ms FROM placement_responses"
        ).fetchone() == ("item-1", "bonjour", 1, 20.0, 1200)
    finally:
        connection.close()


def test_current_catalogue_database_migrates_to_placement_storage(tmp_path, monkeypatch) -> None:
    database = tmp_path / "learners.sqlite3"
    connection = sqlite3.connect(database)
    connection.executescript(BASE_SCHEMA)
    connection.executescript(MIGRATION_1)
    connection.executescript(MIGRATION_2)
    for statement in MIGRATION_3:
        connection.execute(statement)
    connection.execute("PRAGMA user_version = 3")
    connection.commit()
    connection.close()
    monkeypatch.setenv("SUMMERDAY_DATA_DIR", str(tmp_path))

    assert list_profiles() == []

    connection = sqlite3.connect(database)
    try:
        assert connection.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,)
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'placement_%' ORDER BY name"
        ).fetchall() == [("placement_responses",), ("placement_results",), ("placement_sessions",)]
    finally:
        connection.close()
