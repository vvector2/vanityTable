"""Runs the sync Lambda handler locally: pipenv run python -m local.run_local [--max-pages 1]

Run from syncJob/src, so the handler and its packages import as they do on Lambda.
"""

import argparse
import json
import logging

from handler import lambda_handler

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", help="OLX search query (default: toaletki)")
    parser.add_argument("--max-pages", type=int, help="stop after this many pages")
    parser.add_argument("--delay", type=float, help="seconds to wait between pages, plus 0-0.5 s random (default: 0.5)")
    parser.add_argument("--job-id", help="scan job to report on, e.g. one created by the UI's scan button")
    parser.add_argument("--search-id", help="search to scan (needs LISTING_API_URL); default: all active searches")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    event = {
        "query": args.query,
        "max_pages": args.max_pages,
        "delay": args.delay,
        "job_id": args.job_id,
        "search_id": args.search_id,
    }
    result = lambda_handler({k: v for k, v in event.items() if v is not None}, None)
    print(json.dumps(result, indent=2, ensure_ascii=False))
