from pathlib import Path
import sqlite3

import httpx
import pytest

from services.api.main import app
from services.api.learners import MIGRATION_1, SCHEMA_VERSION, list_profiles
from services.config import application_date


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def publish_today(tmp_path: Path) -> None:
    lesson_dir = tmp_path / "lessons"
    lesson_dir.mkdir()
    fixture = Path("content/fixtures/daily-lesson.json")
    (lesson_dir / f"{application_date().isoformat()}.json").write_text(fixture.read_text())


def test_legacy_learner_database_migrates_without_losing_progress(tmp_path: Path, monkeypatch) -> None:
    database = tmp_path / "learners.sqlite3"
    connection = sqlite3.connect(database)
    connection.executescript(
        """
        CREATE TABLE learner_profiles (
            id INTEGER PRIMARY KEY,
            display_name TEXT NOT NULL COLLATE NOCASE UNIQUE,
            created_at TEXT NOT NULL
        );
        CREATE TABLE vocabulary_progress (
            profile_id INTEGER NOT NULL REFERENCES learner_profiles(id),
            lesson_id TEXT NOT NULL,
            vocabulary_index INTEGER NOT NULL CHECK (vocabulary_index >= 0),
            lexical_item TEXT NOT NULL,
            mastery_state TEXT CHECK (mastery_state IN ('known', 'review') OR mastery_state IS NULL),
            quality_rating TEXT CHECK (quality_rating IN ('too_easy', 'suitable', 'too_hard', 'irrelevant') OR quality_rating IS NULL),
            updated_at TEXT NOT NULL,
            PRIMARY KEY (profile_id, lesson_id, vocabulary_index)
        );
        INSERT INTO learner_profiles VALUES (1, 'Alex', '2026-07-30T00:00:00+00:00');
        INSERT INTO vocabulary_progress VALUES (1, 'legacy-lesson', 0, 'vivre', 'known', NULL, '2026-07-30T00:00:00+00:00');
        """
    )
    connection.executescript(MIGRATION_1)
    connection.execute(
        """
        INSERT INTO lexemes (language_code, lemma, canonical_form, part_of_speech, multiword_expression)
        VALUES ('fr', 'Café', 'Café', 'noun', 0)
        """
    )
    connection.execute("PRAGMA user_version = 1")
    connection.commit()
    connection.close()
    monkeypatch.setenv("SUMMERDAY_DATA_DIR", str(tmp_path))

    assert list_profiles()[0].display_name == "Alex"

    connection = sqlite3.connect(database)
    try:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert connection.execute("SELECT mastery_state FROM vocabulary_progress").fetchone()[0] == "known"
        assert connection.execute(
            "SELECT normalized_lemma, normalized_canonical_form FROM lexemes"
        ).fetchone() == ("café", "café")
        assert connection.execute("SELECT language_code FROM learner_language_profiles ORDER BY language_code").fetchall() == [
            ("en",),
            ("fr",),
        ]
    finally:
        connection.close()


def test_newer_learner_database_is_not_modified(tmp_path: Path, monkeypatch) -> None:
    database = tmp_path / "learners.sqlite3"
    connection = sqlite3.connect(database)
    connection.execute("CREATE TABLE newer_schema_data (id INTEGER PRIMARY KEY)")
    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    connection.commit()
    connection.close()
    monkeypatch.setenv("SUMMERDAY_DATA_DIR", str(tmp_path))

    with pytest.raises(RuntimeError, match=f"newer than supported {SCHEMA_VERSION}"):
        list_profiles()

    connection = sqlite3.connect(database)
    try:
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        ).fetchall() == [("newer_schema_data",)]
    finally:
        connection.close()


@pytest.mark.anyio
async def test_profiles_keep_progress_and_quality_feedback(tmp_path: Path, monkeypatch) -> None:
    publish_today(tmp_path)
    monkeypatch.setenv("SUMMERDAY_DATA_DIR", str(tmp_path))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        created = await client.post("/api/profiles", json={"display_name": "Alex"})
        profile = created.json()
        duplicate = await client.post("/api/profiles", json={"display_name": "alex"})
        lesson_id = (await client.get("/api/lessons/today")).json()["id"]
        initial = await client.get(f"/api/profiles/{profile['id']}/lessons/today/progress")
        known = await client.put(
            f"/api/profiles/{profile['id']}/lessons/today/progress/0",
            json={"lesson_id": lesson_id, "mastery_state": "known"},
        )
        reviewed = await client.put(
            f"/api/profiles/{profile['id']}/lessons/today/progress/1",
            json={"lesson_id": lesson_id, "mastery_state": "review", "quality_rating": "too_hard"},
        )
        cleared = await client.put(
            f"/api/profiles/{profile['id']}/lessons/today/progress/1",
            json={"lesson_id": lesson_id, "clear_quality_rating": True},
        )
        saved = await client.get(f"/api/profiles/{profile['id']}/lessons/today/progress")

    assert created.status_code == 201
    assert duplicate.status_code == 409
    assert initial.json()["rated_items"] == 0
    assert known.json()["mastery_percent"] == 100
    assert reviewed.json()["known_items"] == 1
    assert reviewed.json()["rated_items"] == 2
    assert reviewed.json()["mastery_percent"] == 50
    assert cleared.json()["items"][1]["quality_rating"] is None
    assert saved.json()["items"] == [
        {"vocabulary_index": 0, "mastery_state": "known", "quality_rating": None},
        {"vocabulary_index": 1, "mastery_state": "review", "quality_rating": None},
    ]
    connection = sqlite3.connect(tmp_path / "learners.sqlite3")
    try:
        assert connection.execute(
            "SELECT language_code FROM learner_language_profiles WHERE profile_id = ? ORDER BY language_code",
            (profile["id"],),
        ).fetchall() == [("en",), ("fr",)]
    finally:
        connection.close()


@pytest.mark.anyio
async def test_profile_progress_rejects_invalid_requests(tmp_path: Path, monkeypatch) -> None:
    publish_today(tmp_path)
    monkeypatch.setenv("SUMMERDAY_DATA_DIR", str(tmp_path))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        blank = await client.post("/api/profiles", json={"display_name": " "})
        created = await client.post("/api/profiles", json={"display_name": "Alex"})
        profile_id = created.json()["id"]
        lesson_id = (await client.get("/api/lessons/today")).json()["id"]
        empty = await client.put(f"/api/profiles/{profile_id}/lessons/today/progress/0", json={})
        missing = await client.get("/api/profiles/999/lessons/today/progress")
        out_of_range = await client.put(
            f"/api/profiles/{profile_id}/lessons/today/progress/99",
            json={"lesson_id": lesson_id, "mastery_state": "known"},
        )
        stale = await client.put(
            f"/api/profiles/{profile_id}/lessons/today/progress/0",
            json={"lesson_id": "stale-lesson", "mastery_state": "known"},
        )
        progress = await client.get(f"/api/profiles/{profile_id}/lessons/today/progress")

    assert blank.status_code == 422
    assert empty.status_code == 422
    assert missing.status_code == 404
    assert out_of_range.status_code == 404
    assert stale.status_code == 409
    assert progress.json()["items"] == []
