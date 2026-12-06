"""JobOrchestrator Lambda: the scan saga's orchestrator, triggered by the orchestrator queue.

Reads ScanRequested (from the Listings API) and the scrapers' results (EntryAnalyzed,
PageScraped, PageFailed), and sends the next steps to the scraper queue. See saga/orchestrator.py.

Env: LISTING_API_URL, COGNITO_* (sync_common/settings.py), SCRAPER_QUEUE_URL.
"""

from saga.orchestrator import Orchestrator
from sync_common.queues import SqsSender, handle_sqs_event
from sync_common.settings import api_client, setup_logging

setup_logging()
_orchestrator: Orchestrator | None = None


def orchestrator() -> Orchestrator:
    """Built on first use and kept for the warm Lambda, so the access token is reused."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = Orchestrator(api_client(), SqsSender())
    return _orchestrator


def lambda_handler(event, context):
    return handle_sqs_event(event, orchestrator().handle)
