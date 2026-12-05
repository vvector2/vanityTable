"""AI search chat use case behind POST /chat/search. See docs/feature/AiSearch.Feature.md, sections 4 and 7.

The API keeps no conversation state: every call carries all the user's messages so far. Tokens are
reserved against the daily limit before the model is called, so an exhausted limit never reaches it.
"""

import logging

from app.api_layer.errors import ApiError
from app.core.chat import ChatResult, result_of
from app.infra.ai.criteria_model import CriteriaModel, ModelFailed, ModelUnavailable
from app.infra.db.usage_repository import UsageLimitExceeded, UsageRepository, utc_day

logger = logging.getLogger(__name__)


def search_chat(
    model: CriteriaModel, usage: UsageRepository, user_id: str, messages: list[str], daily_limit: int
) -> ChatResult:
    day = utc_day()
    reserved = model.reservation(messages)
    try:
        usage.reserve(user_id, day, reserved, daily_limit)
    except UsageLimitExceeded:
        raise ApiError(429, "LIMIT_EXCEEDED", "Daily AI search limit reached, try again tomorrow") from None

    try:
        extraction = model.extract(messages)
    except ModelUnavailable as error:
        usage.adjust(user_id, day, -reserved)
        logger.error("AI search unavailable: %s", error)
        raise ApiError(503, "AI_UNAVAILABLE", "AI search is unavailable") from None
    except ModelFailed as error:
        usage.adjust(user_id, day, -reserved)
        logger.error("AI search model failed: %s", error)
        raise ApiError(502, "MODEL_ERROR", "AI search failed, try again") from None

    usage.adjust(user_id, day, extraction.total_tokens - reserved)
    return result_of(extraction)
