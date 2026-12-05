"""The contract of the model that turns the user's text into search criteria.
See docs/feature/AiSearch.Feature.md, section 6.

Implementations: anthropic_model.AnthropicCriteriaModel (Claude) and fake_model.FakeCriteriaModel
(hard-coded answers for local runs and the e2e test, `AI_PROVIDER=fake`).
"""

import math
from typing import Protocol

from app.core.chat import MAX_OUTPUT_TOKENS, Extraction

# Rough size of the system prompt and schema in tokens, for the reservation only.
PROMPT_TOKENS_ESTIMATE = 900


class ModelUnavailable(Exception):
    """The model cannot be used now: no API key, no credits left, spend cap reached."""


class ModelFailed(Exception):
    """The call failed or the answer could not be used."""


class CriteriaModel(Protocol):
    def reservation(self, messages: list[str]) -> int:
        """Upper estimate of the tokens one call with these messages uses, reserved before it."""
        ...

    def extract(self, messages: list[str]) -> Extraction: ...


def user_content(messages: list[str]) -> str:
    return "\n".join(f"{number}. {message}" for number, message in enumerate(messages, start=1))


def estimate_reservation(messages: list[str]) -> int:
    # About 2 characters per token is on the high side for Polish text, so this overestimates.
    return PROMPT_TOKENS_ESTIMATE + math.ceil(len(user_content(messages)) / 2) + MAX_OUTPUT_TOKENS


