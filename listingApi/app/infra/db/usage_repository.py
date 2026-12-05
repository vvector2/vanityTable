"""DynamoDB access for the Usage table: model tokens per user per UTC day. See docs/schema.md.

Tokens are reserved with a conditional update before a model call, so the daily limit holds even
for parallel calls, and corrected to the real count afterwards. Items expire through TTL.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from botocore.exceptions import ClientError

RETENTION = timedelta(days=2)


class UsageLimitExceeded(Exception):
    pass


def usage_key(user_id: str, day: str) -> str:
    return f"{user_id}#{day}"


def utc_day(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).strftime("%Y-%m-%d")


class UsageRepository:
    def __init__(self, table: Any) -> None:
        self._table = table

    def reserve(self, user_id: str, day: str, tokens: int, limit: int, now: datetime | None = None) -> None:
        """Adds `tokens` to the day's counter unless that would go over `limit`."""
        now = now or datetime.now(UTC)
        try:
            self._table.update_item(
                Key={"id": usage_key(user_id, day)},
                UpdateExpression="ADD tokens :tokens SET expiresAt = if_not_exists(expiresAt, :expires)",
                ConditionExpression="attribute_not_exists(tokens) OR tokens <= :room",
                ExpressionAttributeValues={
                    ":tokens": tokens,
                    ":room": limit - tokens,
                    ":expires": int((now + RETENTION).timestamp()),
                },
            )
        except ClientError as error:
            if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise UsageLimitExceeded(user_id) from error
            raise

    def adjust(self, user_id: str, day: str, delta: int) -> None:
        """Corrects a reservation by `delta` tokens (negative gives tokens back)."""
        if delta:
            self._table.update_item(
                Key={"id": usage_key(user_id, day)},
                UpdateExpression="ADD tokens :delta",
                ExpressionAttributeValues={":delta": delta},
            )
