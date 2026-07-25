from pathlib import Path

import httpx
import pytest

from services.api.main import app
from services.config import application_date


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def publish_today(tmp_path: Path) -> None:
    lesson_dir = tmp_path / "lessons"
    lesson_dir.mkdir()
    fixture = Path("content/fixtures/daily-lesson.json")
    (lesson_dir / f"{application_date().isoformat()}.json").write_text(fixture.read_text())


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
