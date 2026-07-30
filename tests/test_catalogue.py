import json
import sqlite3
from pathlib import Path

from services.catalogue import VocabularyRecord, VocabularySource, import_catalogue, import_records, lookup_senses


def test_catalogue_import_combines_sources_and_normalises_lookup(tmp_path: Path, monkeypatch) -> None:
    cefrj = tmp_path / "cefrj.csv"
    cefrj.write_text("headword,pos,CEFR\nactually,adverb,A2\n")
    lexique = tmp_path / "lexique.tsv"
    lexique.write_text("ortho\tlemme\tcgram\tfreqlemfilms2\nse passe\tse passer\tVER\t100\n")
    fuol = tmp_path / "fuol.jsonl"
    fuol.write_text(json.dumps({"entry_word": "se passer", "base_word": "se passer", "upos": "VERB"}) + "\n")
    monkeypatch.setenv("SUMMERDAY_DATA_DIR", str(tmp_path / "data"))

    assert import_catalogue(cefrj, lexique, fuol) == {"cefrj": 1, "lexique": 1, "fuol": 1}

    english = lookup_senses("en", "ACTUALLY", "adverb")
    french = lookup_senses("fr", "  se   passer  ", "VERB")
    assert english[0].display_cefr == "A2"
    assert english[0].difficulty_score == 30
    assert french[0].difficulty_source == "frequency_derived"
    assert french[0].frequency_score == 100
    assert french[0].usefulness_score == 1
    assert french[0].needs_review is True

    connection = sqlite3.connect(tmp_path / "data" / "learners.sqlite3")
    try:
        assert connection.execute("SELECT id FROM vocabulary_sources ORDER BY id").fetchall() == [
            ("cefrj-vocabulary-profile",),
            ("french-university-word-list",),
            ("lexique",),
        ]
        assert connection.execute(
            "SELECT source_id FROM lexeme_sense_evidence ORDER BY source_id"
        ).fetchall() == [
            ("cefrj-vocabulary-profile",),
            ("french-university-word-list",),
            ("lexique",),
        ]
    finally:
        connection.close()


def test_catalogue_preserves_distinct_senses(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SUMMERDAY_DATA_DIR", str(tmp_path / "data"))
    source = VocabularySource("test", "Test data", "1", "https://example.test", "CC0", "Test data")
    records = [
        VocabularyRecord(source, "run-move", "en", "run", "run", "verb", "move-quickly", "reviewed_cefr", 50, "B1", 1),
        VocabularyRecord(source, "run-operate", "en", "run", "run", "verb", "operate-business", "reviewed_cefr", 70, "B2", 1),
    ]

    assert import_records(records) == 2
    assert [sense.definition_key for sense in lookup_senses("en", "run", "verb")] == [
        "move-quickly",
        "operate-business",
    ]


def test_catalogue_lookup_includes_exact_and_normalised_matches(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SUMMERDAY_DATA_DIR", str(tmp_path / "data"))
    source = VocabularySource("test", "Test data", "1", "https://example.test", "CC0", "Test data")
    records = [
        VocabularyRecord(source, "cafe-composed", "fr", "Café", "Café", "noun", "composed", "reviewed_cefr", 30, "A2", 1),
        VocabularyRecord(source, "cafe-decomposed", "fr", "Café", "Café", "noun", "decomposed", "reviewed_cefr", 50, "B1", 1),
    ]

    assert import_records(records) == 2
    assert [sense.definition_key for sense in lookup_senses("fr", "Café", "noun")] == ["composed", "decomposed"]


def test_catalogue_replaces_evidence_for_a_new_source_version(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SUMMERDAY_DATA_DIR", str(tmp_path / "data"))
    version_one = VocabularySource("versioned", "Test data", "1", "https://example.test", "CC0", "Test data")
    version_two = VocabularySource("versioned", "Test data", "2", "https://example.test", "CC0", "Test data")

    assert import_records([
        VocabularyRecord(version_one, "obsolete", "en", "obsolete", "obsolete", "noun", "obsolete", "reviewed_cefr", 10, "A1", 1),
        VocabularyRecord(version_one, "keep-v1", "en", "keep", "keep", "noun", "keep", "reviewed_cefr", 30, "A2", 1),
    ]) == 2
    assert import_records([
        VocabularyRecord(version_two, "keep-v2", "en", "keep", "keep", "noun", "keep", "reviewed_cefr", 70, "B2", 1),
    ]) == 1

    assert lookup_senses("en", "obsolete", "noun") == []
    assert lookup_senses("en", "keep", "noun")[0].difficulty_score == 70
    connection = sqlite3.connect(tmp_path / "data" / "learners.sqlite3")
    try:
        assert connection.execute(
            """
            SELECT s.is_active FROM lexeme_senses AS s
            JOIN lexemes AS l ON l.id = s.lexeme_id
            WHERE l.canonical_form = 'obsolete'
            """
        ).fetchone() == (0,)
        assert connection.execute("SELECT version FROM vocabulary_sources WHERE id = 'versioned'").fetchone() == ("2",)
        assert connection.execute(
            "SELECT source_record_id FROM lexeme_sense_evidence WHERE source_id = 'versioned'"
        ).fetchall() == [("keep-v2",)]
    finally:
        connection.close()
