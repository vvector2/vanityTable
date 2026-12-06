"""Which scraped listings go on to the publisher.

The matching rules (fuzzy keywords, excluded words, price, active, photo; docs/domain.md section
Matching rules) are not built yet, so every listing passes, as before the scan pipeline.
"""

from typing import Any


def matching_listings(listings: list[dict[str, Any]], criteria: dict[str, Any]) -> list[dict[str, Any]]:
    return list(listings)
