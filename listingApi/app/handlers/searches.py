"""Search use cases behind the /searches endpoints. They take and return app.core classes."""

import logging

from app.api_layer.errors import ApiError
from app.core.listing import ListingCounts
from app.core.search import NewSearch, Search, SearchOverview, SearchStatus, image_key_for
from app.infra.aws.s3.image_store import ImageStore
from app.infra.db.listing_repository import ListingRepository
from app.infra.db.search_repository import SearchNotFound, SearchRepository
from app.services.image_processing import ImageTooLarge, InvalidImage, process_image

logger = logging.getLogger(__name__)


def _overview(search: Search, counts: ListingCounts, images: ImageStore) -> SearchOverview:
    image_url = images.url(search.image_key) if search.image_key else None
    return SearchOverview(search, counts, image_url)


def list_searches(
    searches: SearchRepository,
    listings: ListingRepository,
    images: ImageStore,
    user_id: str,
    status: SearchStatus | None,
) -> list[SearchOverview]:
    """Newest first. Without `status`: the caller's searches (home screen). With `status`: every
    user's searches in that status, for the sync job, whose token belongs to no user."""
    found = searches.list_by_status(status) if status else searches.list_for_user(user_id)
    return [_overview(search, listings.counts(search.id), images) for search in found]


def create(
    searches: SearchRepository, images: ImageStore, user_id: str, search: NewSearch, image: bytes
) -> SearchOverview:
    """Validates the image before anything is stored, stores it, then the search. If storing the
    search fails, the image is deleted again (AiSearch.Feature.md, section 5)."""
    try:
        jpeg = process_image(image)
    except ImageTooLarge as error:
        raise ApiError(413, "PAYLOAD_TOO_LARGE", str(error)) from None
    except InvalidImage as error:
        raise ApiError(400, "VALIDATION_ERROR", f"image: {error}") from None

    search_id = searches.new_id()
    key = image_key_for(user_id, search_id)
    images.put(key, jpeg)
    try:
        created = searches.create(user_id, search, search_id=search_id, image_key=key)
    except Exception:
        try:
            images.delete(key)
        except Exception:  # noqa: BLE001 - the original error matters more
            logger.exception("Could not delete image %s of a search that was not created", key)
        raise
    return _overview(created, ListingCounts.empty(), images)


def get(
    searches: SearchRepository, listings: ListingRepository, images: ImageStore, search_id: str
) -> SearchOverview:
    try:
        search = searches.get(search_id)
    except SearchNotFound:
        raise ApiError(404, "NOT_FOUND", f"Search {search_id} not found") from None
    return _overview(search, listings.counts(search_id), images)


def delete(
    searches: SearchRepository, listings: ListingRepository, images: ImageStore, search_id: str
) -> None:
    """Deletes the listings and the image first, so a failure leaves the search in place and the
    call can be retried."""
    try:
        search = searches.get(search_id)
    except SearchNotFound:
        raise ApiError(404, "NOT_FOUND", f"Search {search_id} not found") from None
    listings.delete_for_search(search_id)
    if search.image_key:
        images.delete(search.image_key)
    try:
        searches.delete(search_id)
    except SearchNotFound:
        raise ApiError(404, "NOT_FOUND", f"Search {search_id} not found") from None
