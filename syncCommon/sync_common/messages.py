"""Messages between the scan pipeline Lambdas, sent as JSON SQS message bodies.

Every message has `type`, `jobId` and `searchId`. Field names are camelCase on the wire,
like the Listings API. See docs/feature/SyncScaling.Feature.md, section Messages.

| Message         | Queue        | Sent by                |
| --------------- | ------------ | ---------------------- |
| ScanRequested   | orchestrator | Listings API           |
| AnalyzeEntry    | scraper      | JobOrchestrator        |
| EntryAnalyzed   | orchestrator | OlxScraper             |
| ScrapePage      | scraper      | JobOrchestrator        |
| PageScraped     | orchestrator | OlxScraper             |
| PageFailed      | orchestrator | OlxScraper             |
| PublishListing  | publisher    | OlxScraper             |
"""

import json
from dataclasses import asdict, dataclass, field, fields
from typing import Any, ClassVar


class MessageError(ValueError):
    """A message body is not valid JSON or not a known message."""


@dataclass(frozen=True)
class Message:
    type: ClassVar[str]
    jobId: str
    searchId: str

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.type, **asdict(self)}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)


@dataclass(frozen=True)
class ScanRequested(Message):
    """The UI started a scan (POST /scan-job). The job already exists with status `created`.

    `maxPages` limits the pages scanned (local test runs); None scans every page."""

    type: ClassVar[str] = "ScanRequested"
    maxPages: int | None = None


@dataclass(frozen=True)
class AnalyzeEntry(Message):
    """Load the first results page: how many pages there are, plus page 1's listings."""

    type: ClassVar[str] = "AnalyzeEntry"
    source: str
    criteria: dict[str, Any]
    maxPages: int | None = None


@dataclass(frozen=True)
class EntryAnalyzed(Message):
    """Page 1 was read. Its matches are already on the publisher queue.

    `totalPages` is already limited by AnalyzeEntry.maxPages and the scraper's MAX_PAGES."""

    type: ClassVar[str] = "EntryAnalyzed"
    totalPages: int
    found: int
    matched: int


@dataclass(frozen=True)
class ScrapePage(Message):
    """Load one results page (2..totalPages)."""

    type: ClassVar[str] = "ScrapePage"
    source: str
    criteria: dict[str, Any]
    page: int


@dataclass(frozen=True)
class PageScraped(Message):
    """A page was read. Its matches are already on the publisher queue."""

    type: ClassVar[str] = "PageScraped"
    page: int
    found: int
    matched: int


@dataclass(frozen=True)
class PageFailed(Message):
    """A page could not be read. `blocked`: the source asked us to stop (429, captcha)."""

    type: ClassVar[str] = "PageFailed"
    page: int
    error: str
    blocked: bool = False


@dataclass(frozen=True)
class PublishListing(Message):
    """One matching listing (adapter contract, docs/domain.md section Source listing)."""

    type: ClassVar[str] = "PublishListing"
    source: str
    listing: dict[str, Any] = field(default_factory=dict)


MESSAGE_TYPES: dict[str, type[Message]] = {
    cls.type: cls
    for cls in (ScanRequested, AnalyzeEntry, EntryAnalyzed, ScrapePage, PageScraped, PageFailed, PublishListing)
}


def parse_message(body: str | dict[str, Any]) -> Message:
    """Parses an SQS message body. Raises MessageError on bad JSON, an unknown type or bad fields."""
    if isinstance(body, str):
        try:
            data = json.loads(body)
        except json.JSONDecodeError as error:
            raise MessageError(f"Message body is not JSON: {error}") from error
    else:
        data = body
    if not isinstance(data, dict):
        raise MessageError("Message body is not a JSON object")
    message_type = data.get("type")
    cls = MESSAGE_TYPES.get(message_type)  # type: ignore[arg-type]
    if cls is None:
        raise MessageError(f"Unknown message type {message_type!r}")
    names = {f.name for f in fields(cls)}
    try:
        return cls(**{key: value for key, value in data.items() if key in names})
    except TypeError as error:
        raise MessageError(f"Bad {message_type} message: {error}") from error
