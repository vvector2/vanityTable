"""ListingPublisher's work for one message: add one matching listing to its search.

`POST /listings` is idempotent (`sourceId` is the key): 201 created, 409 already known. A known
listing is never changed, so a sync never overwrites a decision. Any other failure raises, so
SQS delivers the message again and, after its maxReceiveCount, moves it to the dead-letter queue.
"""

import logging
from typing import Any, Protocol

from sync_common.listing_api_client import CreateOutcome
from sync_common.messages import Message, PublishListing

logger = logging.getLogger(__name__)


class ListingCreator(Protocol):
    def create_listing(self, source: str, search_id: str, listing: dict[str, Any]) -> CreateOutcome: ...


class Publisher:
    def __init__(self, api: ListingCreator) -> None:
        self._api = api

    def handle(self, message: Message) -> None:
        if not isinstance(message, PublishListing):
            logger.warning("Ignoring %s for job %s: not a publisher message", message.type, message.jobId)
            return
        outcome = self._api.create_listing(message.source, message.searchId, message.listing)
        logger.info(
            "Job %s: listing %s:%s %s", message.jobId, message.source, message.listing.get("olx_id"), outcome.value
        )
