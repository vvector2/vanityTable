"""ListingPublisher Lambda: writes the listings OlxScraper found, from the publisher queue.

Env: LISTING_API_URL, COGNITO_* (sync_common/settings.py). See publisher.py.
"""

from publisher import Publisher
from sync_common.queues import handle_sqs_event
from sync_common.settings import api_client, setup_logging

setup_logging()
_publisher: Publisher | None = None


def publisher() -> Publisher:
    """Built on first use and kept for the warm Lambda, so the access token is reused."""
    global _publisher
    if _publisher is None:
        _publisher = Publisher(api_client())
    return _publisher


def lambda_handler(event, context):
    return handle_sqs_event(event, publisher().handle)
