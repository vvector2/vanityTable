"""Starts a scan by putting a ScanRequested on the local orchestrator queue. Local only.

Usage: python -m sync_common.local_send_scan --search-id <id> [--job-id <id>] [--max-pages 1]
Used by quickSync (scripts/local/quick-sync.ps1) with the app running (launch). The job id
need not exist: the orchestrator's first PUT /scan-job/{id} creates it.
"""

import argparse
import os
import uuid

from sync_common.messages import ScanRequested
from sync_common.queues import SqsSender

DEFAULT_QUEUE = "http://localhost:4566/000000000000/toaletka-scan-orchestrator"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--search-id", required=True)
    parser.add_argument("--job-id", help="default: a new id")
    parser.add_argument("--max-pages", type=int, help="default: every page")
    parser.add_argument("--queue-url", default=os.environ.get("ORCHESTRATOR_QUEUE_URL", DEFAULT_QUEUE))
    args = parser.parse_args()

    message = ScanRequested(args.job_id or str(uuid.uuid4()), args.search_id, maxPages=args.max_pages)
    SqsSender().send(args.queue_url, message)
    print(f"Scan job {message.jobId} requested for search {message.searchId}")


if __name__ == "__main__":
    main()
