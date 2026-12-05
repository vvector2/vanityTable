"""POST /chat/search bodies. See docs/feature/AiSearch.Feature.md, section 4."""

from typing import Annotated

from pydantic import Field, StringConstraints

from app.core.chat import MAX_MESSAGE_CHARS, MAX_MESSAGES, ChatResult, ChatStatus, DraftCriteria
from app.dto.common import CamelModel
from app.dto.searches import LocationDto

Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_MESSAGE_CHARS)]


class SearchChatRequest(CamelModel):
    """All the user's messages of this chat so far, oldest first. The API keeps no state."""

    messages: list[Message] = Field(min_length=1, max_length=MAX_MESSAGES)


class DraftCriteriaDto(CamelModel):
    """Criteria collected so far. `keywords` may be empty and `priceMax` null while `Incomplete`."""

    keywords: list[str]
    exclude_keywords: list[str]
    price_min: int | None = None
    price_max: int | None = None
    location: LocationDto | None = None
    description: str | None = None

    @classmethod
    def from_core(cls, criteria: DraftCriteria) -> "DraftCriteriaDto":
        return cls(
            keywords=criteria.keywords,
            exclude_keywords=criteria.exclude_keywords,
            price_min=criteria.price_min,
            price_max=criteria.price_max,
            location=LocationDto.from_core(criteria.location) if criteria.location else None,
            description=criteria.description,
        )


class SearchChatResponse(CamelModel):
    """`Complete` when `keywords` and `priceMax` are set (decided by the API, not the model); then
    `question` is null and the UI asks for the image. `Incomplete` carries one Polish question
    asking for everything missing."""

    status: ChatStatus
    title: str
    criteria: DraftCriteriaDto
    question: str | None = None

    @classmethod
    def from_core(cls, result: ChatResult) -> "SearchChatResponse":
        return cls(
            status=result.status,
            title=result.title,
            criteria=DraftCriteriaDto.from_core(result.criteria),
            question=result.question,
        )
