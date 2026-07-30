import os
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from services.api.schemas import (
    LearnerProfile,
    LessonProgress,
    VocabularyProgress,
    VocabularyProgressUpdate,
)
from services.config import supported_language_codes


BASE_SCHEMA = """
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

SCHEMA_VERSION = 3

MIGRATION_1 = """
CREATE TABLE IF NOT EXISTS learner_language_profiles (
    profile_id INTEGER NOT NULL REFERENCES learner_profiles(id),
    language_code TEXT NOT NULL,
    vocabulary_ability REAL,
    ability_confidence REAL,
    display_cefr TEXT,
    article_target_difficulty REAL,
    daily_new_item_limit INTEGER NOT NULL DEFAULT 5 CHECK (daily_new_item_limit >= 1),
    is_enabled INTEGER NOT NULL DEFAULT 1 CHECK (is_enabled IN (0, 1)),
    placement_provider TEXT,
    placement_version TEXT,
    last_calibrated_at TEXT,
    PRIMARY KEY (profile_id, language_code)
);

CREATE TABLE IF NOT EXISTS lexemes (
    id INTEGER PRIMARY KEY,
    language_code TEXT NOT NULL,
    lemma TEXT NOT NULL,
    canonical_form TEXT NOT NULL,
    part_of_speech TEXT NOT NULL,
    multiword_expression INTEGER NOT NULL DEFAULT 0 CHECK (multiword_expression IN (0, 1)),
    UNIQUE (language_code, canonical_form, part_of_speech)
);

CREATE TABLE IF NOT EXISTS lexeme_senses (
    id INTEGER PRIMARY KEY,
    lexeme_id INTEGER NOT NULL REFERENCES lexemes(id),
    definition_key TEXT NOT NULL,
    difficulty_score REAL,
    display_cefr TEXT,
    difficulty_confidence REAL,
    difficulty_source TEXT,
    frequency_score REAL,
    usefulness_score REAL,
    grammar_metadata TEXT,
    source_version TEXT,
    UNIQUE (lexeme_id, definition_key)
);

CREATE TABLE IF NOT EXISTS learner_lexical_states (
    profile_id INTEGER NOT NULL REFERENCES learner_profiles(id),
    lexeme_sense_id INTEGER NOT NULL REFERENCES lexeme_senses(id),
    status TEXT NOT NULL DEFAULT 'unknown' CHECK (status IN (
        'unknown', 'probable_known', 'probable_unknown', 'learning', 'known', 'deferred', 'suspended'
    )),
    first_seen_at TEXT,
    last_seen_at TEXT,
    last_feedback_at TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (profile_id, lexeme_sense_id)
);

CREATE TABLE IF NOT EXISTS calibration_events (
    id INTEGER PRIMARY KEY,
    profile_id INTEGER NOT NULL REFERENCES learner_profiles(id),
    language_code TEXT NOT NULL,
    lexeme_sense_id INTEGER REFERENCES lexeme_senses(id),
    lesson_id TEXT,
    event_type TEXT NOT NULL CHECK (event_type IN (
        'placement_correct', 'placement_incorrect', 'already_known', 'good_fit', 'too_hard',
        'verified_correct', 'verified_incorrect'
    )),
    item_difficulty REAL,
    ability_before REAL,
    ability_after REAL,
    evidence_weight REAL NOT NULL,
    occurred_at TEXT NOT NULL
);
"""

MIGRATION_2 = """
ALTER TABLE lexemes ADD COLUMN normalized_lemma TEXT;
ALTER TABLE lexemes ADD COLUMN normalized_canonical_form TEXT;
ALTER TABLE lexeme_senses ADD COLUMN needs_review INTEGER NOT NULL DEFAULT 0 CHECK (needs_review IN (0, 1));

CREATE INDEX IF NOT EXISTS lexemes_normalized_lemma ON lexemes (language_code, normalized_lemma, part_of_speech);
CREATE INDEX IF NOT EXISTS lexemes_normalized_canonical_form ON lexemes (language_code, normalized_canonical_form, part_of_speech);

CREATE TABLE IF NOT EXISTS vocabulary_sources (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    source_url TEXT NOT NULL,
    license TEXT NOT NULL,
    citation TEXT NOT NULL,
    imported_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lexeme_sense_evidence (
    lexeme_sense_id INTEGER NOT NULL REFERENCES lexeme_senses(id),
    source_id TEXT NOT NULL REFERENCES vocabulary_sources(id),
    source_record_id TEXT NOT NULL,
    difficulty_score REAL,
    display_cefr TEXT,
    difficulty_confidence REAL,
    frequency_score REAL,
    usefulness_score REAL,
    needs_review INTEGER NOT NULL DEFAULT 0 CHECK (needs_review IN (0, 1)),
    PRIMARY KEY (lexeme_sense_id, source_id, source_record_id)
);
"""

MIGRATION_3 = (
    "ALTER TABLE lexeme_sense_evidence ADD COLUMN difficulty_source TEXT;",
    "ALTER TABLE lexeme_senses ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1));",
)

MIGRATIONS = ((1, MIGRATION_1), (2, MIGRATION_2), (3, MIGRATION_3))


def normalise(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _backfill_catalogue_values(connection: sqlite3.Connection) -> None:
    rows = connection.execute("SELECT id, lemma, canonical_form FROM lexemes").fetchall()
    connection.executemany(
        "UPDATE lexemes SET normalized_lemma = ?, normalized_canonical_form = ? WHERE id = ?",
        ((normalise(row["lemma"]), normalise(row["canonical_form"]), row["id"]) for row in rows),
    )
    connection.execute(
        """
        UPDATE lexeme_sense_evidence SET difficulty_source = CASE
            WHEN source_id = 'cefrj-vocabulary-profile' THEN 'reviewed_cefr'
            WHEN source_id = 'lexique' THEN 'frequency_derived'
            WHEN difficulty_score IS NULL THEN 'usefulness_only'
            ELSE COALESCE(
                (SELECT difficulty_source FROM lexeme_senses WHERE id = lexeme_sense_id),
                'reviewed_cefr'
            )
        END
        """
    )


def _connect() -> sqlite3.Connection:
    data_dir = Path(os.getenv("SUMMERDAY_DATA_DIR", "data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(data_dir / "learners.sqlite3")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    _migrate(connection)
    _add_missing_language_profiles(connection)
    return connection


def _migrate(connection: sqlite3.Connection) -> None:
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        raise RuntimeError(f"learner database schema version {version} is newer than supported {SCHEMA_VERSION}")
    connection.executescript(BASE_SCHEMA)
    for migration_version, migration in MIGRATIONS:
        if version < migration_version:
            if migration_version == 3:
                connection.execute("BEGIN")
                for statement in migration:
                    connection.execute(statement)
                _backfill_catalogue_values(connection)
            else:
                connection.executescript(migration)
            connection.execute(f"PRAGMA user_version = {migration_version}")
            version = migration_version
        connection.commit()


def _add_missing_language_profiles(connection: sqlite3.Connection, profile_id: int | None = None) -> None:
    profile_clause = "WHERE id = ?" if profile_id is not None else ""
    parameters = (profile_id,) if profile_id is not None else ()
    for language_code in supported_language_codes():
        connection.execute(
            f"""
            INSERT OR IGNORE INTO learner_language_profiles (profile_id, language_code)
            SELECT id, ? FROM learner_profiles {profile_clause}
            """,
            (language_code, *parameters),
        )
    connection.commit()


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
        _add_missing_language_profiles(connection, cursor.lastrowid)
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
