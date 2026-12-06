"""Scan recipes: which source a search is scanned on and where its steps run.

Today every search is scanned on OLX. A new source is a new adapter project (like olxScraper)
reading its own queue, plus a recipe here.
"""

import os
from dataclasses import dataclass

DEFAULT_SOURCE = "olx"


@dataclass(frozen=True)
class Recipe:
    source: str
    # Env variable with the URL of the queue the source's scraper reads.
    scraper_queue_env: str

    @property
    def scraper_queue_url(self) -> str:
        url = os.environ.get(self.scraper_queue_env)
        if not url:
            raise RuntimeError(f"{self.scraper_queue_env} must be set")
        return url


RECIPES = {
    "olx": Recipe(source="olx", scraper_queue_env="SCRAPER_QUEUE_URL"),
}


def recipe_for(search: dict) -> Recipe:
    """Searches have no source field yet, so every search uses the default source."""
    return RECIPES[search.get("source") or DEFAULT_SOURCE]
