"""Sending messages to SQS and handling SQS-triggered Lambda events.

Lambda reads the queues through event source mappings with ReportBatchItemFailures: a handler
returns the ids of the records it could not process, and only those go back to the queue.
"""

import logging
from collections.abc import Callable, Iterable
from typing import Any, Protocol

from sync_common.messages import Message, MessageError, parse_message

logger = logging.getLogger(__name__)

# SendMessageBatch takes at most 10 entries.
BATCH_SIZE = 10


class Sender(Protocol):
    def send(self, queue_url: str, message: Message) -> None: ...

    def send_all(self, queue_url: str, messages: Iterable[Message]) -> None: ...


class QueueSendError(Exception):
    """SQS refused one or more messages."""


class SqsSender:
    """Sends messages with boto3. The endpoint follows AWS_ENDPOINT_URL_SQS (LocalStack locally)."""

    def __init__(self, client: Any = None) -> None:
        if client is None:
            import boto3

            client = boto3.client("sqs")
        self._sqs = client

    def send(self, queue_url: str, message: Message) -> None:
        self._sqs.send_message(QueueUrl=queue_url, MessageBody=message.to_json())

    def send_all(self, queue_url: str, messages: Iterable[Message]) -> None:
        batch: list[Message] = []
        for message in messages:
            batch.append(message)
            if len(batch) == BATCH_SIZE:
                self._send_batch(queue_url, batch)
                batch = []
        if batch:
            self._send_batch(queue_url, batch)

    def _send_batch(self, queue_url: str, batch: list[Message]) -> None:
        entries = [{"Id": str(i), "MessageBody": m.to_json()} for i, m in enumerate(batch)]
        response = self._sqs.send_message_batch(QueueUrl=queue_url, Entries=entries)
        failed = response.get("Failed") or []
        if failed:
            raise QueueSendError(f"{len(failed)} of {len(batch)} messages not sent: {failed[:3]}")


def handle_sqs_event(event: dict[str, Any], handle: Callable[[Message], None]) -> dict[str, Any]:
    """Calls `handle` for every record and returns the Lambda partial batch response.

    A record whose body is not a valid message is logged and dropped: retrying cannot fix it.
    A record whose handler raises is reported as failed, so SQS delivers it again (and after
    maxReceiveCount moves it to the dead-letter queue).
    """
    failures = []
    for record in event.get("Records") or []:
        message_id = record.get("messageId")
        try:
            message = parse_message(record.get("body") or "")
        except MessageError:
            logger.exception("Dropping bad message %s: %.500s", message_id, record.get("body"))
            continue
        try:
            handle(message)
        except Exception:
            logger.exception("Message %s (%s, job %s) failed", message_id, message.type, message.jobId)
            failures.append({"itemIdentifier": message_id})
    return {"batchItemFailures": failures}
