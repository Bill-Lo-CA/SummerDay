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
