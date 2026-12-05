"""S3 access for the searches' reference images. See docs/awsArchitecture.md and AiSearch.Feature.md, section 5.

The bucket is private; the UI shows an image through a short-lived presigned URL.
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)

URL_LIFETIME_SECONDS = 15 * 60


class ImageStore:
    def __init__(self, s3: Any, bucket: str, presign_s3: Any | None = None) -> None:
        self._s3 = s3
        self._bucket = bucket
        # Presigned URLs are opened by the browser, which may reach S3 at another address than
        # the API does (LocalStack in Docker Compose); a separate client signs for that address.
        self._presign_s3 = presign_s3 or s3

    def put(self, key: str, jpeg: bytes) -> None:
        self._s3.put_object(Bucket=self._bucket, Key=key, Body=jpeg, ContentType="image/jpeg")

    def delete(self, key: str) -> None:
        """Deleting a key that does not exist is not an error in S3."""
        self._s3.delete_object(Bucket=self._bucket, Key=key)

    def url(self, key: str) -> str:
        # Signed locally, no S3 call.
        return self._presign_s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket, "Key": key},
            ExpiresIn=URL_LIFETIME_SECONDS,
        )
