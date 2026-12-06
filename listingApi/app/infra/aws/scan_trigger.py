"""Starts a scan's saga: puts a ScanRequested message on the orchestrator queue (SQS).

See docs/feature/SyncScaling.Feature.md. The message shape is defined in
syncCommon/sync_common/messages.py; it is written here by hand, since the API does not depend
on that package: `{"type": "ScanRequested", "jobId": ..., "searchId": ...}`.
"""

import json
import logging
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

logger = logging.getLogger(__name__)


class ScanTriggerFailed(Exception):
    pass


class ScanTrigger:
    """Sends the job to the orchestrator queue. The endpoint follows AWS_ENDPOINT_URL_SQS or
    AWS_ENDPOINT_URL (LocalStack in local runs and the e2e test).

    Without a queue URL nothing is sent; the job waits until it times out.
    """

    def __init__(self, sqs_client: Any, queue_url: str | None) -> None:
        self._sqs = sqs_client
        self._queue_url = queue_url

    def request_scan(self, job_id: str, search_id: str) -> None:
        if not self._queue_url:
            logger.warning("SCAN_QUEUE_URL not set, scan job %s of search %s was not sent", job_id, search_id)
            return
        body = {"type": "ScanRequested", "jobId": job_id, "searchId": search_id}
        try:
            self._sqs.send_message(QueueUrl=self._queue_url, MessageBody=json.dumps(body))
        except (ClientError, BotoCoreError) as error:
            raise ScanTriggerFailed(str(error)) from error
