import json

import pytest

from sync_common.messages import (
    AnalyzeEntry,
    MessageError,
    PageFailed,
    PublishListing,
    ScanRequested,
    parse_message,
)
from sync_common.queues import QueueSendError, SqsSender, handle_sqs_event


def test_message_round_trip_keeps_type_and_camel_case_fields():
    message = AnalyzeEntry("job-1", "search-1", source="olx", criteria={"keywords": ["toaletka"]}, maxPages=2)
    body = message.to_json()
    assert json.loads(body) == {
        "type": "AnalyzeEntry",
        "jobId": "job-1",
        "searchId": "search-1",
        "source": "olx",
        "criteria": {"keywords": ["toaletka"]},
        "maxPages": 2,
    }
    assert parse_message(body) == message


def test_scan_requested_from_the_api_needs_only_ids():
    assert parse_message('{"type":"ScanRequested","jobId":"j","searchId":"s"}') == ScanRequested("j", "s")


def test_unknown_fields_are_ignored_and_defaults_apply():
    message = parse_message({"type": "PageFailed", "jobId": "j", "searchId": "s", "page": 3, "error": "x", "extra": 1})
    assert message == PageFailed("j", "s", page=3, error="x", blocked=False)


@pytest.mark.parametrize(
    "body",
    ["not json", "[1]", '{"type":"Nope","jobId":"j","searchId":"s"}', '{"type":"PageFailed","jobId":"j"}'],
)
def test_bad_bodies_raise_message_error(body):
    with pytest.raises(MessageError):
        parse_message(body)


def record(message_id, body):
    return {"messageId": message_id, "body": body}


def test_handle_sqs_event_reports_only_failed_records_and_drops_bad_ones():
    handled = []

    def handle(message):
        if message.jobId == "boom":
            raise RuntimeError("fail")
        handled.append(message.jobId)

    event = {
        "Records": [
            record("1", ScanRequested("ok", "s").to_json()),
            record("2", ScanRequested("boom", "s").to_json()),
            record("3", "garbage"),
        ]
    }
    assert handle_sqs_event(event, handle) == {"batchItemFailures": [{"itemIdentifier": "2"}]}
    assert handled == ["ok"]


class FakeSqs:
    def __init__(self, fail=False):
        self.batches = []
        self.single = []
        self.fail = fail

    def send_message(self, QueueUrl, MessageBody):
        self.single.append((QueueUrl, MessageBody))

    def send_message_batch(self, QueueUrl, Entries):
        self.batches.append((QueueUrl, Entries))
        return {"Failed": [{"Id": "0"}]} if self.fail else {"Successful": Entries}


def test_send_all_sends_batches_of_ten():
    sqs = FakeSqs()
    messages = [PublishListing("j", "s", source="olx", listing={"olx_id": str(i)}) for i in range(23)]
    SqsSender(sqs).send_all("url", messages)
    assert [len(entries) for _, entries in sqs.batches] == [10, 10, 3]


def test_send_all_with_nothing_sends_nothing():
    sqs = FakeSqs()
    SqsSender(sqs).send_all("url", [])
    assert sqs.batches == []


def test_refused_batch_entries_raise():
    with pytest.raises(QueueSendError):
        SqsSender(FakeSqs(fail=True)).send_all("url", [ScanRequested("j", "s")])
