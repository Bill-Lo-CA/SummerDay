from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PlacementItem:
    provider_item_id: str
    prompt: str
    item_difficulty: float | None = None
    lexeme_sense_id: int | None = None


@dataclass(frozen=True)
class PlacementResponse:
    provider_item_id: str
    response: str
    correct: bool | None
    response_time_ms: int | None = None


@dataclass(frozen=True)
class PlacementEstimate:
    vocabulary_ability: float
    ability_confidence: float


class VocabularyPlacementProvider(Protocol):
    language_code: str
    provider_name: str
    provider_version: str

    def start_session(self) -> None: ...

    def next_item(self) -> PlacementItem | None: ...

    def record_response(self, response: PlacementResponse) -> None: ...

    def complete_session(self) -> None: ...

    def estimate_ability(self) -> PlacementEstimate: ...
