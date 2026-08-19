import os
import mimetypes
import sqlite3
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from services.api.learners import (
    create_profile,
    lesson_progress,
    list_profiles,
    placement_results,
    save_manual_placement,
    update_lesson_progress,
)
from services.api.schemas import (
    DailyLesson,
    LearnerProfile,
    LearnerProfileCreate,
    LessonProgress,
    PlacementManualOverride,
    PlacementResult,
    VocabularyProgressUpdate,
)
from services.audio.storage import resolve_media_path
from services.config import application_date, application_timezone

app = FastAPI(title="SummerDay API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["*"],
)


def current_lesson() -> DailyLesson:
    data_dir = Path(os.getenv("SUMMERDAY_DATA_DIR", "data"))
    path = data_dir / "lessons" / f"{application_date().isoformat()}.json"
    if not path.exists():
        raise HTTPException(404, "Today's lesson has not been published.")
    return DailyLesson.model_validate_json(path.read_text())


@app.get("/api/lessons/today", response_model=DailyLesson)
def today_lesson() -> DailyLesson:
    return current_lesson()


@app.get("/api/profiles", response_model=list[LearnerProfile])
def profiles() -> list[LearnerProfile]:
    return list_profiles()


@app.post("/api/profiles", response_model=LearnerProfile, status_code=201)
def add_profile(profile: LearnerProfileCreate) -> LearnerProfile:
    display_name = profile.display_name.strip()
    if not display_name:
        raise HTTPException(422, "Profile name cannot be blank.")
    try:
        return create_profile(display_name)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "A profile with that name already exists.") from exc


@app.get("/api/profiles/{profile_id}/placements", response_model=list[PlacementResult])
def profile_placements(profile_id: int) -> list[PlacementResult]:
    results = placement_results(profile_id)
    if results is None:
        raise HTTPException(404, "Profile not found.")
    return results


@app.post("/api/profiles/{profile_id}/placements/manual", response_model=PlacementResult, status_code=201)
def save_manual_profile_placement(profile_id: int, override: PlacementManualOverride) -> PlacementResult:
    try:
        result = save_manual_placement(profile_id, override)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Profile not found.")
    return result


@app.get("/api/profiles/{profile_id}/lessons/today/progress", response_model=LessonProgress)
def today_progress(profile_id: int) -> LessonProgress:
    lesson = current_lesson()
    progress = lesson_progress(profile_id, lesson.id, len(lesson.core_vocabulary))
    if progress is None:
        raise HTTPException(404, "Profile not found.")
    return progress


@app.put("/api/profiles/{profile_id}/lessons/today/progress/{vocabulary_index}", response_model=LessonProgress)
def save_today_progress(
    profile_id: int,
    vocabulary_index: int,
    update: VocabularyProgressUpdate,
) -> LessonProgress:
    if update.clear_quality_rating and update.quality_rating is not None:
        raise HTTPException(422, "Provide a quality rating or clear it, not both.")
    if update.mastery_state is None and update.quality_rating is None and not update.clear_quality_rating:
        raise HTTPException(422, "Provide mastery_state, quality_rating, or clear_quality_rating.")
    lesson = current_lesson()
    if update.lesson_id != lesson.id:
        raise HTTPException(409, "Today's lesson changed. Reload the page before saving progress.")
    if vocabulary_index < 0 or vocabulary_index >= len(lesson.core_vocabulary):
        raise HTTPException(404, "Vocabulary item not found.")
    progress = update_lesson_progress(
        profile_id,
        lesson.id,
        vocabulary_index,
        lesson.core_vocabulary[vocabulary_index].lexical_item,
        update,
        len(lesson.core_vocabulary),
    )
    if progress is None:
        raise HTTPException(404, "Profile not found.")
    return progress


@app.get("/media/{asset_path:path}")
def media(asset_path: str) -> FileResponse:
    media_root = Path(os.getenv("SUMMERDAY_MEDIA_DIR", str(Path(os.getenv("SUMMERDAY_DATA_DIR", "data")) / "media")))
    try:
        path = resolve_media_path(media_root, asset_path)
    except ValueError as exc:
        raise HTTPException(404, "Media asset not found.") from exc
    if not path.is_file():
        raise HTTPException(404, "Media asset not found.")
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "public, max-age=31536000, immutable"})


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "timezone": str(application_timezone())}
