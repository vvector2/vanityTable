import pytest

from handler import lambda_handler  # noqa: F401 - the handler module must import without AWS
from publisher import Publisher
from sync_common.listing_api_client import CreateOutcome, ListingApiError
from sync_common.messages import PublishListing, ScanRequested
from sync_common.queues import handle_sqs_event

LISTING = {"olx_id": "123", "title": "Toaletka PRL", "price": 250, "url": "https://olx.pl/d/123", "photo_urls": []}


class FakeApi:
    def __init__(self, outcome=CreateOutcome.CREATED, error=None):
        self.created = []
        self.outcome = outcome
        self.error = error

    def create_listing(self, source, search_id, listing):
        if self.error:
            raise self.error
        self.created.append((source, search_id, listing["olx_id"]))
        return self.outcome


def event(*messages):
    return {"Records": [{"messageId": str(i), "body": m.to_json()} for i, m in enumerate(messages)]}


@pytest.mark.parametrize("outcome", [CreateOutcome.CREATED, CreateOutcome.ALREADY_EXISTS])
def test_created_and_known_listings_are_done(outcome):
    api = FakeApi(outcome)
    result = handle_sqs_event(event(PublishListing("j", "s", source="olx", listing=LISTING)), Publisher(api).handle)
    assert result == {"batchItemFailures": []}
    assert api.created == [("olx", "s", "123")]


def test_failed_create_goes_back_to_the_queue():
    api = FakeApi(error=ListingApiError("HTTP 503", status=503, transient=True))
    result = handle_sqs_event(event(PublishListing("j", "s", source="olx", listing=LISTING)), Publisher(api).handle)
    assert result == {"batchItemFailures": [{"itemIdentifier": "0"}]}


def test_other_messages_are_ignored():
    api = FakeApi()
    handle_sqs_event(event(ScanRequested("j", "s")), Publisher(api).handle)
    assert api.created == []
