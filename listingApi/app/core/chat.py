"""AI search chat: criteria from free text. See docs/feature/AiSearch.Feature.md.

Plain classes and rules, no framework code. The model only proposes criteria; the code decides
whether they are complete (`keywords` and `priceMax`), never the model.
"""

from dataclasses import dataclass, field
from enum import StrEnum

from app.core.search import Location

# Limits from AiSearch.Feature.md, section 7. The daily token limit is a setting.
MAX_MESSAGE_CHARS = 500
MAX_MESSAGES = 5
MAX_OUTPUT_TOKENS = 400

# Same bounds as the criteria of a created search (dto.searches.CriteriaDto).
MAX_KEYWORDS = 10
KEYWORD_MIN_CHARS = 2
KEYWORD_MAX_CHARS = 50
MAX_TITLE_CHARS = 80
MAX_DESCRIPTION_CHARS = 500
MAX_CITY_CHARS = 80


class ChatStatus(StrEnum):
    COMPLETE = "Complete"
    INCOMPLETE = "Incomplete"


@dataclass(frozen=True)
class DraftCriteria:
    """Criteria collected so far. Unlike Criteria, `keywords` may be empty."""

    keywords: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)
    price_min: int | None = None
    price_max: int | None = None
    location: Location | None = None
    description: str | None = None

    def missing(self) -> list[str]:
        """Fields still needed to create a search, in the order they are asked for."""
        missing = []
        if not self.keywords:
            missing.append("keywords")
        if self.price_max is None:
            missing.append("priceMax")
        return missing


@dataclass(frozen=True)
class Extraction:
    """What the model returned for one chat call, already checked against the criteria bounds."""

    title: str | None
    criteria: DraftCriteria
    question: str | None
    input_tokens: int
    output_tokens: int

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass(frozen=True)
class ChatResult:
    status: ChatStatus
    title: str
    criteria: DraftCriteria
    # Polish question asking for everything missing at once; None when complete.
    question: str | None


# Asked by the code when the model leaves an incomplete answer without a question.
FALLBACK_QUESTIONS = {
    ("keywords",): "Czego dokładnie szukasz?",
    ("priceMax",): "Do jakiej kwoty szukasz?",
    ("keywords", "priceMax"): "Czego dokładnie szukasz i do jakiej kwoty?",
}
DEFAULT_TITLE = "Nowe wyszukiwanie"


def clean_keywords(words: list[str]) -> list[str]:
    """Trimmed, lower-case, unique words within the keyword bounds; at most MAX_KEYWORDS."""
    cleaned: list[str] = []
    for word in words:
        word = " ".join(word.split()).lower()
        if KEYWORD_MIN_CHARS <= len(word) <= KEYWORD_MAX_CHARS and word not in cleaned:
            cleaned.append(word)
    return cleaned[:MAX_KEYWORDS]


def clean_price(value: int | None) -> int | None:
    return value if value is not None and value >= 0 else None


def clean_text(value: str | None, max_chars: int) -> str | None:
    if value is None:
        return None
    value = " ".join(value.split())
    return value[:max_chars] or None


def result_of(extraction: Extraction) -> ChatResult:
    """Decides the status from the criteria, not from the model, and keeps a question only
    when something is missing."""
    criteria = extraction.criteria
    missing = criteria.missing()
    title = extraction.title or (criteria.keywords[0].capitalize() if criteria.keywords else DEFAULT_TITLE)
    if not missing:
        return ChatResult(ChatStatus.COMPLETE, title, criteria, None)
    question = extraction.question or FALLBACK_QUESTIONS[tuple(missing)]
    return ChatResult(ChatStatus.INCOMPLETE, title, criteria, question)
