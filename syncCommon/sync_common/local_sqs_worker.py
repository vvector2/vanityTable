"""Runs a Lambda handler against an SQS queue, like a Lambda event source mapping. Local only.

Usage (from the project's src folder, so `handler` imports as on Lambda):
  python -m sync_common.local_sqs_worker --queue toaletka-scan-scraper --concurrency 4 [--batch-size 1]

Used by launch (scripts/local/launch.ps1) and the end-to-end test (tests/e2e/docker-compose.yml)
against LocalStack SQS (AWS_ENDPOINT_URL_SQS or AWS_ENDPOINT_URL). Each of the `--concurrency`
threads long-polls the queue, calls the handler with an SQS-shaped event and deletes the
records it did not report in `batchItemFailures`; failed records come back after the
queue's visibility timeout.
"""

import argparse
import importlib
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

logger = logging.getLogger("local_sqs_worker")


def load_handler(path: str) -> Callable[[dict[str, Any], Any], Any]:
    module_name, function_name = path.rsplit(".", 1)
    return getattr(importlib.import_module(module_name), function_name)


def queue_url(sqs: Any, queue: str) -> str:
    """URL of a queue given by name or URL, waiting until it exists (LocalStack may still be starting)."""
    if queue.startswith("http"):
        return queue
    while True:
        try:
            return sqs.get_queue_url(QueueName=queue)["QueueUrl"]
        except Exception as error:  # noqa: BLE001 - retried until the queue exists
            logger.info("Waiting for queue %s: %s", queue, error)
            time.sleep(2)


def to_event(url: str, messages: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "Records": [
            {
                "messageId": m["MessageId"],
                "receiptHandle": m["ReceiptHandle"],
                "body": m["Body"],
                "attributes": m.get("Attributes", {}),
                "eventSource": "aws:sqs",
                "eventSourceARN": url,
            }
            for m in messages
        ]
    }


def poll(sqs: Any, url: str, handler: Callable[[dict[str, Any], Any], Any], batch_size: int) -> None:
    while True:
        try:
            response = sqs.receive_message(
                QueueUrl=url, MaxNumberOfMessages=batch_size, WaitTimeSeconds=10, AttributeNames=["All"]
            )
        except Exception:  # noqa: BLE001 - keep polling, like the event source mapping
            logger.exception("Receive failed")
            time.sleep(2)
            continue
        messages = response.get("Messages") or []
        if not messages:
            continue
        try:
            result = handler(to_event(url, messages), None) or {}
            failed = {f["itemIdentifier"] for f in result.get("batchItemFailures") or []}
        except Exception:  # noqa: BLE001 - the whole batch comes back after the visibility timeout
            logger.exception("Handler failed")
            continue
        for m in messages:
            if m["MessageId"] not in failed:
                sqs.delete_message(QueueUrl=url, ReceiptHandle=m["ReceiptHandle"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--queue", required=True, help="queue name or URL")
    parser.add_argument("--handler", default="handler.lambda_handler")
    parser.add_argument("--concurrency", type=int, default=1, help="parallel pollers (Lambda maximum concurrency)")
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument("--name", help="log prefix (default: the queue name)")
    args = parser.parse_args()

    name = args.name or args.queue.rsplit("/", 1)[-1]
    logging.basicConfig(level=logging.INFO, format=f"%(asctime)s %(levelname)s [{name}] %(threadName)s %(message)s")
    import boto3

    sqs = boto3.client("sqs")
    url = queue_url(sqs, args.queue)
    handler = load_handler(args.handler)
    logger.info("Polling %s with %d worker(s), batch size %d", url, args.concurrency, args.batch_size)
    threads = [
        threading.Thread(target=poll, args=(sqs, url, handler, args.batch_size), name=f"w{i + 1}", daemon=True)
        for i in range(max(1, args.concurrency))
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


if __name__ == "__main__":
    main()
