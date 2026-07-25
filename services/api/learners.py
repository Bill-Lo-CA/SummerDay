import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from services.api.schemas import (
    LearnerProfile,
    LessonProgress,
    VocabularyProgress,
    VocabularyProgressUpdate,
)


SCHEMA = """
CREATE TABLE IF NOT EXISTS learner_profiles (
    id INTEGER PRIMARY KEY,
    display_name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vocabulary_progress (
    profile_id INTEGER NOT NULL REFERENCES learner_profiles(id),
    lesson_id TEXT NOT NULL,
    vocabulary_index INTEGER NOT NULL CHECK (vocabulary_index >= 0),
    lexical_item TEXT NOT NULL,
    mastery_state TEXT CHECK (mastery_state IN ('known', 'review') OR mastery_state IS NULL),
    quality_rating TEXT CHECK (quality_rating IN ('too_easy', 'suitable', 'too_hard', 'irrelevant') OR quality_rating IS NULL),
    updated_at TEXT NOT NULL,
    PRIMARY KEY (profile_id, lesson_id, vocabulary_index)
);
"""


def _connect() -> sqlite3.Connection:
    data_dir = Path(os.getenv("SUMMERDAY_DATA_DIR", "data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(data_dir / "learners.sqlite3")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA)
    return connection


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _profile_exists(connection: sqlite3.Connection, profile_id: int) -> bool:
    return connection.execute("SELECT 1 FROM learner_profiles WHERE id = ?", (profile_id,)).fetchone() is not None


def list_profiles() -> list[LearnerProfile]:
    connection = _connect()
    try:
        rows = connection.execute("SELECT id, display_name FROM learner_profiles ORDER BY id").fetchall()
        return [LearnerProfile(id=row["id"], display_name=row["display_name"]) for row in rows]
    finally:
        connection.close()


def create_profile(display_name: str) -> LearnerProfile:
    connection = _connect()
    try:
        cursor = connection.execute(
            "INSERT INTO learner_profiles (display_name, created_at) VALUES (?, ?)",
            (display_name, _timestamp()),
        )
        connection.commit()
        return LearnerProfile(id=cursor.lastrowid, display_name=display_name)
    finally:
        connection.close()


def _progress(lesson_id: str, total_items: int, rows: list[sqlite3.Row]) -> LessonProgress:
    items = [
        VocabularyProgress(
            vocabulary_index=row["vocabulary_index"],
            mastery_state=row["mastery_state"],
            quality_rating=row["quality_rating"],
        )
        for row in rows
    ]
    rated_items = sum(item.mastery_state is not None for item in items)
    known_items = sum(item.mastery_state == "known" for item in items)
    return LessonProgress(
        lesson_id=lesson_id,
        total_items=total_items,
        rated_items=rated_items,
        known_items=known_items,
        completion_percent=round(rated_items * 100 / total_items) if total_items else 0,
        mastery_percent=round(known_items * 100 / rated_items) if rated_items else 0,
        items=items,
    )


def lesson_progress(profile_id: int, lesson_id: str, total_items: int) -> LessonProgress | None:
    connection = _connect()
    try:
        if not _profile_exists(connection, profile_id):
            return None
        rows = connection.execute(
            "SELECT vocabulary_index, mastery_state, quality_rating "
            "FROM vocabulary_progress WHERE profile_id = ? AND lesson_id = ? ORDER BY vocabulary_index",
            (profile_id, lesson_id),
        ).fetchall()
        return _progress(lesson_id, total_items, rows)
    finally:
        connection.close()


def update_lesson_progress(
    profile_id: int,
    lesson_id: str,
    vocabulary_index: int,
    lexical_item: str,
    update: VocabularyProgressUpdate,
    total_items: int,
) -> LessonProgress | None:
    connection = _connect()
    try:
        if not _profile_exists(connection, profile_id):
            return None
        connection.execute(
            """
            INSERT INTO vocabulary_progress (
                profile_id, lesson_id, vocabulary_index, lexical_item, mastery_state, quality_rating, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(profile_id, lesson_id, vocabulary_index) DO UPDATE SET
                lexical_item = excluded.lexical_item,
                mastery_state = COALESCE(excluded.mastery_state, vocabulary_progress.mastery_state),
                quality_rating = CASE WHEN ? THEN NULL ELSE COALESCE(excluded.quality_rating, vocabulary_progress.quality_rating) END,
                updated_at = excluded.updated_at
            """,
            (
                profile_id,
                lesson_id,
                vocabulary_index,
                lexical_item,
                update.mastery_state,
                update.quality_rating,
                _timestamp(),
                update.clear_quality_rating,
            ),
        )
        connection.commit()
        rows = connection.execute(
            "SELECT vocabulary_index, mastery_state, quality_rating "
            "FROM vocabulary_progress WHERE profile_id = ? AND lesson_id = ? ORDER BY vocabulary_index",
            (profile_id, lesson_id),
        ).fetchall()
        return _progress(lesson_id, total_items, rows)
    finally:
        connection.close()
