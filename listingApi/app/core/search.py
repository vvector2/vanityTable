"""Search domain model. See docs/feature/SeachCriteria.Feature.md. Plain classes, no framework code."""

from dataclasses import dataclass, field
from enum import StrEnum

from app.core.listing import ListingCounts


class SearchStatus(StrEnum):
    # Only status for now; pausing comes later.
    ACTIVE = "active"


@dataclass(frozen=True)
class Location:
    city: str
    radius_km: int | None = None


@dataclass(frozen=True)
class Criteria:
    """Filter of a search. Prices are in PLN."""

    keywords: list[str]
    exclude_keywords: list[str] = field(default_factory=list)
    price_min: int | None = None
    price_max: int | None = None
    location: Location | None = None
    # Displayed only; not used for matching.
    description: str | None = None


@dataclass(frozen=True)
class NewSearch:
    """A search the user asked for, before it is stored."""

    title: str
    criteria: Criteria


@dataclass(frozen=True)
class Search:
    id: str
    # Cognito `sub` of the owner.
    user_id: str
    title: str
    criteria: Criteria
    status: SearchStatus
    created_at: str
    updated_at: str
    # S3 key of the reference image (AiSearch.Feature.md, section 5); None on older searches.
    image_key: str | None = None


@dataclass(frozen=True)
class SearchOverview:
    """A search with its listing counts per status, as the home screen shows it."""

    search: Search
    counts: ListingCounts
    # Short-lived presigned URL of the reference image; None when the search has none.
    image_url: str | None = None


def image_key_for(user_id: str, search_id: str) -> str:
    """S3 key of a search's reference image."""
    return f"searches/{user_id}/{search_id}.jpg"
