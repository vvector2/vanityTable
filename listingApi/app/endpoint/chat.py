"""/chat/search: criteria from free text. See docs/feature/AiSearch.Feature.md, section 4.

Endpoints convert between DTOs and app.core classes; the handlers do the work.
"""

from fastapi import APIRouter, Request

from app.api_layer.auth import CurrentUser
from app.api_layer.dependencies import CriteriaModelDep, Usage
from app.dto.chat import SearchChatRequest, SearchChatResponse
from app.endpoint.scopes import searches_write
from app.handlers import chat as handlers

chat_router = APIRouter(prefix="/chat")


@chat_router.post("/search", response_model=SearchChatResponse, dependencies=[searches_write])
def search_chat(
    body: SearchChatRequest, model: CriteriaModelDep, usage: Usage, user_id: CurrentUser, request: Request
) -> SearchChatResponse:
    """Turns the user's messages into criteria. `429` over the daily token limit (the model is not
    called), `502` when the model fails, `503` when AI search is unavailable (no credits)."""
    limit = request.app.state.settings.ai_daily_token_limit
    return SearchChatResponse.from_core(handlers.search_chat(model, usage, user_id, body.messages, limit))
