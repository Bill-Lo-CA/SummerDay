from typing import Literal

from pydantic import BaseModel, Field

from services.audio.models import AudioAssetRef, LessonSentence, SpeechProfile


class VocabularyItem(BaseModel):
    lexical_item: str
    surface_form: str
    part_of_speech: str
    french_definition: str
    english_hint: str
    source_sentence: str
    lemma: str | None = None
    morphology: str | None = None
    spoken_text: str | None = None
    audio: AudioAssetRef | None = None


class VocabularySelection(BaseModel):
    candidate_id: str
    french_definition: str
    english_hint: str
    spoken_text: str | None = None


class LessonFocus(BaseModel):
    title: str
    explanation: str
    evidence: str
    target_phrase: str | None = None
    focus_type: str | None = None
    requirement: str = "required"
    review_status: str = "pending"
    reference_audio: AudioAssetRef | None = None


class LessonGeneration(BaseModel):
    title: str
    core_vocabulary: list[VocabularySelection] = Field(min_length=8, max_length=12)
    morphology_focus: LessonFocus
    pronunciation_focus: LessonFocus


class DailyLesson(BaseModel):
    id: str
    title: str
    level: str
    source_title: str
    source_url: str
    source_revision: str
    article_text: str
    core_vocabulary: list[VocabularyItem] = Field(min_length=8, max_length=12)
    morphology_focus: LessonFocus
    pronunciation_focus: LessonFocus
    sentences: list[LessonSentence] = Field(default_factory=list)
    speech_profile: SpeechProfile | None = None
    learning_audio: AudioAssetRef | None = None
    natural_audio: AudioAssetRef | None = None


MasteryState = Literal["known", "review"]
QualityRating = Literal["too_easy", "suitable", "too_hard", "irrelevant"]


class LearnerProfile(BaseModel):
    id: int
    display_name: str


class LearnerProfileCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=40)


class LearnerLanguageProfile(BaseModel):
    profile_id: int
    language_code: str
    vocabulary_ability: float | None = None
    ability_confidence: float | None = None
    display_cefr: str | None = None
    article_target_difficulty: float | None = None
    daily_new_item_limit: int = Field(ge=1)
    is_enabled: bool
    placement_provider: str | None = None
    placement_version: str | None = None
    last_calibrated_at: str | None = None


class PlacementManualOverride(BaseModel):
    language_code: str = Field(pattern="^[a-z]{2}$")
    vocabulary_ability: float = Field(ge=0, le=100)
    ability_confidence: float = Field(ge=0, le=1)


class PlacementResult(BaseModel):
    session_id: int
    language_code: str
    vocabulary_ability: float
    ability_confidence: float
    display_cefr: str
    answered_items: int = Field(ge=0)
    provider_name: str
    provider_version: str
    completed_at: str


class Lexeme(BaseModel):
    id: int
    language_code: str
    lemma: str
    canonical_form: str
    part_of_speech: str
    multiword_expression: bool


class LexemeSense(BaseModel):
    id: int
    lexeme_id: int
    definition_key: str
    difficulty_score: float | None = None
    display_cefr: str | None = None
    difficulty_confidence: float | None = None
    difficulty_source: str | None = None
    frequency_score: float | None = None
    usefulness_score: float | None = None
    grammar_metadata: str | None = None
    source_version: str | None = None
    needs_review: bool = False


class LearnerLexicalState(BaseModel):
    profile_id: int
    lexeme_sense_id: int
    status: str
    first_seen_at: str | None = None
    last_seen_at: str | None = None
    last_feedback_at: str | None = None
    updated_at: str


class VocabularyProgressUpdate(BaseModel):
    lesson_id: str = Field(min_length=1, max_length=200)
    mastery_state: MasteryState | None = None
    quality_rating: QualityRating | None = None
    clear_quality_rating: bool = False


class VocabularyProgress(BaseModel):
    vocabulary_index: int
    mastery_state: MasteryState | None = None
    quality_rating: QualityRating | None = None


class LessonProgress(BaseModel):
    lesson_id: str
    total_items: int
    rated_items: int
    known_items: int
    completion_percent: int
    mastery_percent: int
    items: list[VocabularyProgress] = Field(default_factory=list)
