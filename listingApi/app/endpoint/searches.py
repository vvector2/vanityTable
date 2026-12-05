"""/searches endpoints. See docs/listingApiSwagger.json.

Endpoints convert between DTOs and app.core classes; the handlers do the work.
"""

from typing import Annotated

from fastapi import APIRouter, File, Form, Response, UploadFile
from pydantic import ValidationError

from app.api_layer.auth import CurrentUser
from app.api_layer.dependencies import Images, Repository, Searches
from app.api_layer.errors import ApiError
from app.core.search import SearchStatus
from app.dto.searches import CreateSearchRequest, SearchDto
from app.endpoint.scopes import searches_read, searches_write
from app.handlers import searches as handlers
from app.services.image_processing import MAX_FILE_BYTES

searches_router = APIRouter(prefix="/searches")
# A search's JSON is a few KB at most.
MAX_SEARCH_PART_BYTES = 64 * 1024


@searches_router.get("", response_model=list[SearchDto], dependencies=[searches_read])
def list_searches(
    searches: Searches,
    repository: Repository,
    images: Images,
    user_id: CurrentUser,
    status: SearchStatus | None = None,
) -> list[SearchDto]:
    found = handlers.list_searches(searches, repository, images, user_id, status)
    return [SearchDto.from_core(overview) for overview in found]


def _parse_search(search: str | UploadFile) -> CreateSearchRequest:
    """The `search` part may be a text field or a JSON file part (a Blob in the browser's FormData)."""
    if not isinstance(search, str):
        search = search.file.read(MAX_SEARCH_PART_BYTES + 1)
        if len(search) > MAX_SEARCH_PART_BYTES:
            raise ApiError(400, "VALIDATION_ERROR", "search: part is too large")
    try:
        return CreateSearchRequest.model_validate_json(search)
    except ValidationError as error:
        message = "; ".join(
            "search" + "".join(f".{part}" for part in e["loc"]) + f": {e['msg']}" for e in error.errors()
        )
        raise ApiError(400, "VALIDATION_ERROR", message) from None


@searches_router.post("", response_model=SearchDto, status_code=201, dependencies=[searches_write])
def create_search(
    search: Annotated[
        str | UploadFile, Form(description="JSON: `title` and `criteria` (CreateSearchRequest); text or a JSON part")
    ],
    image: Annotated[UploadFile, File(description="Reference image: JPEG, PNG or WebP, up to 5 MB")],
    searches: Searches,
    images: Images,
    user_id: CurrentUser,
) -> SearchDto:
    """multipart/form-data with two parts. The image is validated before anything is stored:
    `400 VALIDATION_ERROR` (missing image, format, dimensions, criteria), `413` over 5 MB."""
    body = _parse_search(search)
    # One byte over the limit is enough to know it is too big, without reading it all.
    data = image.file.read(MAX_FILE_BYTES + 1)
    return SearchDto.from_core(handlers.create(searches, images, user_id, body.to_core(), data))


@searches_router.get("/{search_id}", response_model=SearchDto, dependencies=[searches_read])
def get_search(search_id: str, searches: Searches, repository: Repository, images: Images) -> SearchDto:
    return SearchDto.from_core(handlers.get(searches, repository, images, search_id))


@searches_router.delete("/{search_id}", status_code=204, dependencies=[searches_write])
def delete_search(search_id: str, searches: Searches, repository: Repository, images: Images) -> Response:
    handlers.delete(searches, repository, images, search_id)
    return Response(status_code=204)
