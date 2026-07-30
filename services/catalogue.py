import argparse
import csv
import json
import math
import sqlite3
import unicodedata
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from io import TextIOWrapper
from itertools import chain
from pathlib import Path
from typing import TextIO

from services.api.learners import _connect, _timestamp, normalise
from services.api.schemas import LexemeSense


CEFR_SCORES = {"A1": 10.0, "A2": 30.0, "B1": 50.0, "B2": 70.0, "C1": 85.0, "C2": 95.0}


@dataclass(frozen=True)
class VocabularySource:
    id: str
    name: str
    version: str
    source_url: str
    license: str
    citation: str


@dataclass(frozen=True)
class VocabularyRecord:
    source: VocabularySource
    source_record_id: str
    language_code: str
    lemma: str
    canonical_form: str
    part_of_speech: str
    definition_key: str
    difficulty_source: str
    difficulty_score: float | None = None
    display_cefr: str | None = None
    difficulty_confidence: float | None = None
    frequency_score: float | None = None
    usefulness_score: float | None = None
    needs_review: bool = False


CEFRJ_SOURCE = VocabularySource(
    id="cefrj-vocabulary-profile",
    name="CEFR-J Vocabulary Profile",
    version="1.5",
    source_url="https://github.com/openlanguageprofiles/olp-en-cefrj/blob/master/cefrj-vocabulary-profile-1.5.csv",
    license="Commercial use permitted with citation",
    citation="Tono, Y. CEFR-J Wordlist Version 1.5, Tokyo University of Foreign Studies.",
)
LEXIQUE_SOURCE = VocabularySource(
    id="lexique",
    name="Lexique",
    version="4.00",
    source_url="https://www.lexique.org/",
    license="CC BY-SA 4.0",
    citation="New, B., Pallier, C., Schalchli, G., Bourgin, J., & Gimenes, M. (2026). Lexique 4.",
)
FUOL_SOURCE = VocabularySource(
    id="french-university-word-list",
    name="French University Word List",
    version="2026-05-12",
    source_url="https://spraakbanken.gu.se/resurser/data/karp/fuol.jsonl",
    license="CC BY 4.0",
    citation="Ramnäs, M. & Lindqvist, C. (2026). French University Word List. doi:10.23695/ny62-h089.",
)


POS_ALIASES = {
    "adj": "adjective",
    "adjective": "adjective",
    "adv": "adverb",
    "adverb": "adverb",
    "con": "conjunction",
    "conjunction": "conjunction",
    "det": "determiner",
    "determiner": "determiner",
    "nm": "noun",
    "nf": "noun",
    "nom": "noun",
    "noun": "noun",
    "prep": "preposition",
    "preposition": "preposition",
    "pro": "pronoun",
    "pronoun": "pronoun",
    "v": "verb",
    "ver": "verb",
    "verb": "verb",
}


def _normalise_pos(value: str) -> str:
    normalized = normalise(value).replace("-", "")
    return POS_ALIASES.get(normalized, normalized)


def _definition_key(language_code: str, lemma: str, part_of_speech: str) -> str:
    return f"unresolved:{language_code}:{normalise(lemma)}:{part_of_speech}"


def _frequency_difficulty(frequency: float) -> float:
    # ponytail: frequency is a starting proxy; replace it with reviewed French CEFR data when available.
    return round(max(0.0, min(100.0, 100.0 - 20.0 * math.log10(frequency + 1.0))), 2)


def _score_cefr(score: float) -> str:
    for ceiling, cefr in ((20, "A1"), (40, "A2"), (60, "B1"), (80, "B2"), (90, "C1")):
        if score <= ceiling:
            return cefr
    return "C2"


def cefrj_records(path: Path) -> Iterator[VocabularyRecord]:
    with path.open(newline="", encoding="utf-8-sig") as source:
        for row_number, row in enumerate(csv.DictReader(source), start=2):
            lemma = row["headword"].strip()
            part_of_speech = _normalise_pos(row["pos"])
            cefr = row["CEFR"].strip().upper()
            if not lemma or cefr not in CEFR_SCORES:
                continue
            yield VocabularyRecord(
                source=CEFRJ_SOURCE,
                source_record_id=str(row_number),
                language_code="en",
                lemma=lemma,
                canonical_form=lemma,
                part_of_speech=part_of_speech,
                definition_key=_definition_key("en", lemma, part_of_speech),
                difficulty_source="reviewed_cefr",
                difficulty_score=CEFR_SCORES[cefr],
                display_cefr=cefr,
                difficulty_confidence=1.0,
            )


def _header(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(character for character in decomposed if character.isascii() and character.isalnum()).casefold()


def _value(row: dict[str, str], *names: str) -> str | None:
    fields = {_header(key): value for key, value in row.items() if key and value}
    for name in names:
        value = fields.get(name)
        if value:
            return value.strip()
    return None


def _rows(path: Path) -> Iterator[dict[str, str]]:
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            names = sorted(name for name in archive.namelist() if Path(name).suffix.lower() in {".csv", ".tsv", ".txt"})
            if not names:
                raise ValueError("Lexique archive contains no text table")
            with archive.open(names[0]) as raw:
                with TextIOWrapper(raw, encoding="utf-8-sig") as source:
                    yield from _dict_rows(source)
        return
    with path.open(newline="", encoding="utf-8-sig") as source:
        yield from _dict_rows(source)


def _dict_rows(source: TextIO) -> Iterator[dict[str, str]]:
    first_line = source.readline()
    if not first_line:
        return
    delimiter = "\t" if first_line.count("\t") >= first_line.count(";") else ";"
    if delimiter == ";" and first_line.count(",") > first_line.count(";"):
        delimiter = ","
    yield from csv.DictReader(chain((first_line,), source), delimiter=delimiter)


def _number(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value.replace(" ", "").replace(",", "."))
    except ValueError:
        return None


def lexique_records(path: Path) -> Iterator[VocabularyRecord]:
    for row_number, row in enumerate(_rows(path), start=2):
        lemma = _value(row, "lemma", "lemme", "3lemme", "lemmas")
        part_of_speech = _value(row, "partofspeech", "pos", "cgram", "4cgram")
        frequency = _number(_value(
            row,
            "freqlemfilms2",
            "freqlemfilms",
            "freqlivres",
            "frequency",
            "freq",
        ))
        if not lemma or not part_of_speech or frequency is None or frequency < 0:
            continue
        normalized_pos = _normalise_pos(part_of_speech)
        score = _frequency_difficulty(frequency)
        yield VocabularyRecord(
            source=LEXIQUE_SOURCE,
            source_record_id=str(row_number),
            language_code="fr",
            lemma=lemma,
            canonical_form=lemma,
            part_of_speech=normalized_pos,
            definition_key=_definition_key("fr", lemma, normalized_pos),
            difficulty_source="frequency_derived",
            difficulty_score=score,
            display_cefr=_score_cefr(score),
            difficulty_confidence=0.5,
            frequency_score=frequency,
            needs_review=True,
        )


def fuol_records(path: Path) -> Iterator[VocabularyRecord]:
    with path.open(encoding="utf-8") as source:
        for row_number, line in enumerate(source, start=1):
            row = json.loads(line)
            lemma = row.get("base_word", "").strip()
            part_of_speech = _normalise_pos(row.get("upos", ""))
            if not lemma or not part_of_speech:
                continue
            yield VocabularyRecord(
                source=FUOL_SOURCE,
                source_record_id=str(row_number),
            language_code="fr",
            lemma=lemma,
            canonical_form=lemma,
                part_of_speech=part_of_speech,
                definition_key=_definition_key("fr", lemma, part_of_speech),
                difficulty_source="usefulness_only",
                usefulness_score=1.0,
            )


def _save_source(connection: sqlite3.Connection, source: VocabularySource) -> None:
    connection.execute(
        """
        INSERT INTO vocabulary_sources (id, name, version, source_url, license, citation, imported_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            name = excluded.name,
            version = excluded.version,
            source_url = excluded.source_url,
            license = excluded.license,
            citation = excluded.citation,
            imported_at = excluded.imported_at
        """,
        (source.id, source.name, source.version, source.source_url, source.license, source.citation, _timestamp()),
    )


def _maximum(current: float | None, candidate: float | None) -> float | None:
    if candidate is None:
        return current
    return candidate if current is None else max(current, candidate)


def _difficulty_priority(source: str | None) -> int:
    return {"reviewed_cefr": 2, "frequency_derived": 1}.get(source, 0)


def _upsert_record(connection: sqlite3.Connection, record: VocabularyRecord) -> None:
    normalized_lemma = normalise(record.lemma)
    normalized_canonical_form = normalise(record.canonical_form)
    connection.execute(
        """
        INSERT INTO lexemes (
            language_code, lemma, canonical_form, part_of_speech, multiword_expression,
            normalized_lemma, normalized_canonical_form
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(language_code, canonical_form, part_of_speech) DO UPDATE SET
            normalized_lemma = excluded.normalized_lemma,
            normalized_canonical_form = excluded.normalized_canonical_form
        """,
        (
            record.language_code,
            record.lemma,
            record.canonical_form,
            record.part_of_speech,
            " " in normalized_canonical_form,
            normalized_lemma,
            normalized_canonical_form,
        ),
    )
    lexeme = connection.execute(
        "SELECT id FROM lexemes WHERE language_code = ? AND canonical_form = ? AND part_of_speech = ?",
        (record.language_code, record.canonical_form, record.part_of_speech),
    ).fetchone()
    assert lexeme is not None
    connection.execute(
        """
        INSERT OR IGNORE INTO lexeme_senses (
            lexeme_id, definition_key, difficulty_score, display_cefr, difficulty_confidence,
            difficulty_source, frequency_score, usefulness_score, source_version, needs_review
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            lexeme["id"],
            record.definition_key,
            record.difficulty_score,
            record.display_cefr,
            record.difficulty_confidence,
            record.difficulty_source,
            record.frequency_score,
            record.usefulness_score,
            record.source.version,
            record.needs_review,
        ),
    )
    sense = connection.execute(
        """
        SELECT id, difficulty_score, display_cefr, difficulty_confidence, difficulty_source,
               frequency_score, usefulness_score, source_version, needs_review
        FROM lexeme_senses WHERE lexeme_id = ? AND definition_key = ?
        """,
        (lexeme["id"], record.definition_key),
    ).fetchone()
    assert sense is not None
    takes_priority = record.difficulty_score is not None and (
        _difficulty_priority(record.difficulty_source) >= _difficulty_priority(sense["difficulty_source"])
    )
    connection.execute(
        """
        UPDATE lexeme_senses SET
            difficulty_score = ?,
            display_cefr = ?,
            difficulty_confidence = ?,
            difficulty_source = ?,
            frequency_score = ?,
            usefulness_score = ?,
            source_version = ?,
            needs_review = ?
        WHERE id = ?
        """,
        (
            record.difficulty_score if takes_priority else sense["difficulty_score"],
            record.display_cefr if takes_priority else sense["display_cefr"],
            record.difficulty_confidence if takes_priority else sense["difficulty_confidence"],
            record.difficulty_source if takes_priority else sense["difficulty_source"],
            _maximum(sense["frequency_score"], record.frequency_score),
            _maximum(sense["usefulness_score"], record.usefulness_score),
            record.source.version if takes_priority else sense["source_version"],
            record.needs_review if takes_priority else sense["needs_review"],
            sense["id"],
        ),
    )
    connection.execute(
        """
        INSERT INTO lexeme_sense_evidence (
            lexeme_sense_id, source_id, source_record_id, difficulty_score, display_cefr,
            difficulty_confidence, frequency_score, usefulness_score, needs_review, difficulty_source
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(lexeme_sense_id, source_id, source_record_id) DO UPDATE SET
            difficulty_score = excluded.difficulty_score,
            display_cefr = excluded.display_cefr,
            difficulty_confidence = excluded.difficulty_confidence,
            frequency_score = excluded.frequency_score,
            usefulness_score = excluded.usefulness_score,
            needs_review = excluded.needs_review,
            difficulty_source = excluded.difficulty_source
        """,
        (
            sense["id"],
            record.source.id,
            record.source_record_id,
            record.difficulty_score,
            record.display_cefr,
            record.difficulty_confidence,
            record.frequency_score,
            record.usefulness_score,
            record.needs_review,
            record.difficulty_source,
        ),
    )


def _refresh_sense(connection: sqlite3.Connection, sense_id: int) -> None:
    rows = connection.execute(
        """
        SELECT e.*, v.version AS source_version
        FROM lexeme_sense_evidence AS e
        JOIN vocabulary_sources AS v ON v.id = e.source_id
        WHERE e.lexeme_sense_id = ?
        ORDER BY e.source_id, e.source_record_id
        """,
        (sense_id,),
    ).fetchall()
    if not rows:
        connection.execute(
            """
            UPDATE lexeme_senses SET
                difficulty_score = NULL, display_cefr = NULL, difficulty_confidence = NULL,
                difficulty_source = NULL, frequency_score = NULL, usefulness_score = NULL,
                source_version = NULL, needs_review = 0, is_active = 0
            WHERE id = ?
            """,
            (sense_id,),
        )
        return
    difficulty_rows = [row for row in rows if row["difficulty_score"] is not None]
    primary = max(
        difficulty_rows or rows,
        key=lambda row: (_difficulty_priority(row["difficulty_source"]), row["difficulty_confidence"] or 0.0),
    )
    connection.execute(
        """
        UPDATE lexeme_senses SET
            difficulty_score = ?, display_cefr = ?, difficulty_confidence = ?, difficulty_source = ?,
            frequency_score = ?, usefulness_score = ?, source_version = ?, needs_review = ?, is_active = 1
        WHERE id = ?
        """,
        (
            primary["difficulty_score"],
            primary["display_cefr"],
            primary["difficulty_confidence"],
            primary["difficulty_source"],
            max((row["frequency_score"] for row in rows if row["frequency_score"] is not None), default=None),
            max((row["usefulness_score"] for row in rows if row["usefulness_score"] is not None), default=None),
            primary["source_version"],
            primary["needs_review"] if difficulty_rows else any(row["needs_review"] for row in rows),
            sense_id,
        ),
    )


def import_records(records: Iterable[VocabularyRecord]) -> int:
    connection = _connect()
    try:
        iterator = iter(records)
        try:
            first = next(iterator)
        except StopIteration:
            return 0
        source = first.source
        with connection:
            existing = connection.execute(
                "SELECT version FROM vocabulary_sources WHERE id = ?", (source.id,)
            ).fetchone()
            affected_sense_ids: list[int] = []
            if existing is not None and existing["version"] != source.version:
                affected_sense_ids = [
                    row["lexeme_sense_id"]
                    for row in connection.execute(
                        "SELECT DISTINCT lexeme_sense_id FROM lexeme_sense_evidence WHERE source_id = ?",
                        (source.id,),
                    )
                ]
                connection.execute("DELETE FROM lexeme_sense_evidence WHERE source_id = ?", (source.id,))
            _save_source(connection, source)
            count = 0
            for record in chain((first,), iterator):
                if record.source != source:
                    raise ValueError("import_records accepts one source at a time")
                _upsert_record(connection, record)
                count += 1
            for sense_id in affected_sense_ids:
                _refresh_sense(connection, sense_id)
        return count
    finally:
        connection.close()


def import_catalogue(
    cefrj_path: Path | None = None,
    lexique_path: Path | None = None,
    fuol_path: Path | None = None,
) -> dict[str, int]:
    if not any((cefrj_path, lexique_path, fuol_path)):
        raise ValueError("provide at least one catalogue source")
    sources = {}
    if cefrj_path:
        sources["cefrj"] = cefrj_records(cefrj_path)
    if lexique_path:
        sources["lexique"] = lexique_records(lexique_path)
    if fuol_path:
        sources["fuol"] = fuol_records(fuol_path)
    return {name: import_records(records) for name, records in sources.items()}


def lookup_senses(language_code: str, lexical_item: str, part_of_speech: str | None = None) -> list[LexemeSense]:
    connection = _connect()
    try:
        normalized = normalise(lexical_item)
        clauses = [
            "l.language_code = ?",
            "s.is_active = 1",
            "(l.canonical_form = ? OR l.lemma = ? OR l.normalized_canonical_form = ? OR l.normalized_lemma = ?)",
        ]
        parameters: list[str] = [language_code, lexical_item, lexical_item, normalized, normalized]
        if part_of_speech:
            clauses.append("l.part_of_speech = ?")
            parameters.append(_normalise_pos(part_of_speech))
        rows = connection.execute(
            f"""
            SELECT DISTINCT s.* FROM lexeme_senses AS s
            JOIN lexemes AS l ON l.id = s.lexeme_id
            WHERE {' AND '.join(clauses)} ORDER BY s.id
            """,
            parameters,
        ).fetchall()
        return [
            LexemeSense(
                id=row["id"],
                lexeme_id=row["lexeme_id"],
                definition_key=row["definition_key"],
                difficulty_score=row["difficulty_score"],
                display_cefr=row["display_cefr"],
                difficulty_confidence=row["difficulty_confidence"],
                difficulty_source=row["difficulty_source"],
                frequency_score=row["frequency_score"],
                usefulness_score=row["usefulness_score"],
                grammar_metadata=row["grammar_metadata"],
                source_version=row["source_version"],
                needs_review=bool(row["needs_review"]),
            )
            for row in rows
        ]
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Import local vocabulary catalogue sources.")
    parser.add_argument("command", choices=("import",))
    parser.add_argument("--cefrj", type=Path)
    parser.add_argument("--lexique", type=Path)
    parser.add_argument("--fuol", type=Path)
    arguments = parser.parse_args()
    if arguments.command == "import":
        print(json.dumps(import_catalogue(arguments.cefrj, arguments.lexique, arguments.fuol), sort_keys=True))


if __name__ == "__main__":
    main()
