"""Hard-coded criteria model for local runs and the end-to-end test (`AI_PROVIDER=fake`).
It never calls Anthropic or spends credits."""

import re

from app.core.chat import DraftCriteria, Extraction
from app.infra.ai.criteria_model import estimate_reservation


class FakeCriteriaModel:
    """Hard-coded answers for local runs and the end-to-end test; never calls Anthropic.

    Always proposes a "Retro toaletka" search with the keyword "toaletka". The maximum price is
    the last amount in the messages (e.g. "do 600 zł"), so a text without one is `Incomplete`
    and a reply with one is `Complete`, as with the real model. Each call counts as
    FAKE_INPUT_TOKENS + FAKE_OUTPUT_TOKENS tokens against the daily limit.
    """

    FAKE_INPUT_TOKENS = 1000
    FAKE_OUTPUT_TOKENS = 100
    TITLE = "Retro toaletka"
    KEYWORDS = ["toaletka"]
    QUESTION = "Do jakiej kwoty szukasz?"
    _AMOUNT = re.compile(r"(\d[\d ]*)\s*(?:zł|zl|pln)?", re.IGNORECASE)

    def reservation(self, messages: list[str]) -> int:
        return estimate_reservation(messages)

    def extract(self, messages: list[str]) -> Extraction:
        amounts = [int(match.replace(" ", "")) for text in messages for match in self._AMOUNT.findall(text)]
        price_max = amounts[-1] if amounts else None
        return Extraction(
            title=self.TITLE,
            criteria=DraftCriteria(keywords=list(self.KEYWORDS), price_max=price_max),
            question=None if price_max is not None else self.QUESTION,
            input_tokens=self.FAKE_INPUT_TOKENS,
            output_tokens=self.FAKE_OUTPUT_TOKENS,
        )
