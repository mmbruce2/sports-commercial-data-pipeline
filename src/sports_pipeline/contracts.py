"""Source contracts and row-level validation.

All sources in this project are public or deterministic synthetic fixtures. Fan
records contain only opaque identifiers and one-way hashes of reserved
``example.invalid`` addresses; no real personal information belongs here.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any


class RowValidationError(ValueError):
    """Raised when one source row violates its declared contract."""


Converter = Callable[[str], Any]
Validator = Callable[[Mapping[str, Any]], None]

ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
HEX_64_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def _required_text(value: str) -> str:
    normalized = value.strip()
    if not normalized:
        raise RowValidationError("required text value is empty")
    return normalized


def _identifier(value: str) -> str:
    normalized = _required_text(value).lower()
    if not ID_PATTERN.fullmatch(normalized):
        raise RowValidationError(f"invalid identifier: {value!r}")
    return normalized


def _integer(value: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise RowValidationError(f"expected integer, received {value!r}") from exc


def _iso_date(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError) as exc:
        raise RowValidationError(f"expected ISO date, received {value!r}") from exc


def _iso_datetime(value: str) -> str:
    candidate = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(candidate)
    except (TypeError, ValueError) as exc:
        raise RowValidationError(f"expected ISO datetime, received {value!r}") from exc
    if parsed.tzinfo is None:
        raise RowValidationError("datetime must include a timezone")
    return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _hash(value: str) -> str:
    normalized = value.strip().lower()
    if not HEX_64_PATTERN.fullmatch(normalized):
        raise RowValidationError("email_hash must be 64 lowercase hexadecimal characters")
    return normalized


def _validate_event(row: Mapping[str, Any]) -> None:
    if row["capacity"] <= 0:
        raise RowValidationError("capacity must be positive")


def _validate_campaign(row: Mapping[str, Any]) -> None:
    if row["channel"] not in {"email", "sms", "push", "social"}:
        raise RowValidationError("unsupported campaign channel")
    starts_at = datetime.fromisoformat(row["starts_at"].replace("Z", "+00:00"))
    ends_at = datetime.fromisoformat(row["ends_at"].replace("Z", "+00:00"))
    if ends_at <= starts_at:
        raise RowValidationError("campaign ends_at must be after starts_at")


def _validate_order(row: Mapping[str, Any]) -> None:
    if row["quantity"] <= 0:
        raise RowValidationError("quantity must be positive")
    if row["unit_price_cents"] < 0:
        raise RowValidationError("unit_price_cents cannot be negative")
    if row["order_status"] not in {"completed", "refunded", "cancelled"}:
        raise RowValidationError("unsupported order_status")


def _validate_engagement(row: Mapping[str, Any]) -> None:
    if row["event_type"] not in {"delivered", "open", "click", "unsubscribe"}:
        raise RowValidationError("unsupported engagement event_type")


def _validate_consent(row: Mapping[str, Any]) -> None:
    if row["channel"] not in {"email", "sms", "push"}:
        raise RowValidationError("unsupported consent channel")
    if row["consent_status"] not in {"granted", "revoked"}:
        raise RowValidationError("unsupported consent_status")


@dataclass(frozen=True)
class TableContract:
    """Exact CSV contract for one source entity."""

    entity: str
    fields: tuple[str, ...]
    converters: Mapping[str, Converter]
    target_table: str
    primary_key: str
    foreign_keys: Mapping[str, tuple[str, str]]
    validator: Validator | None = None

    def parse(self, raw: Mapping[str, str]) -> dict[str, Any]:
        if tuple(raw.keys()) != self.fields:
            raise RowValidationError(
                f"{self.entity} row fields do not match contract: {tuple(raw.keys())!r}"
            )
        parsed: dict[str, Any] = {}
        for field in self.fields:
            converter = self.converters.get(field, _required_text)
            try:
                parsed[field] = converter(raw[field])
            except RowValidationError:
                raise
            except Exception as exc:  # defensive boundary around converter functions
                raise RowValidationError(f"{field}: {exc}") from exc
        if self.validator:
            self.validator(parsed)
        return parsed


EVENTS = TableContract(
    entity="events",
    fields=(
        "event_id",
        "event_name",
        "event_date",
        "venue_name",
        "market",
        "capacity",
        "source_updated_at",
    ),
    converters={
        "event_id": _identifier,
        "event_date": _iso_date,
        "capacity": _integer,
        "source_updated_at": _iso_datetime,
    },
    target_table="dim_event",
    primary_key="event_id",
    foreign_keys={},
    validator=_validate_event,
)

FANS = TableContract(
    entity="fans",
    fields=(
        "fan_id",
        "fan_token",
        "email_hash",
        "home_market",
        "created_at",
        "source_updated_at",
    ),
    converters={
        "fan_id": _identifier,
        "fan_token": _identifier,
        "email_hash": _hash,
        "created_at": _iso_datetime,
        "source_updated_at": _iso_datetime,
    },
    target_table="dim_fan",
    primary_key="fan_id",
    foreign_keys={},
)

CAMPAIGNS = TableContract(
    entity="campaigns",
    fields=(
        "campaign_id",
        "campaign_name",
        "channel",
        "starts_at",
        "ends_at",
        "source_updated_at",
    ),
    converters={
        "campaign_id": _identifier,
        "starts_at": _iso_datetime,
        "ends_at": _iso_datetime,
        "source_updated_at": _iso_datetime,
    },
    target_table="dim_campaign",
    primary_key="campaign_id",
    foreign_keys={},
    validator=_validate_campaign,
)

CONSENTS = TableContract(
    entity="consents",
    fields=(
        "consent_event_id",
        "fan_id",
        "channel",
        "consent_status",
        "effective_at",
        "source_updated_at",
    ),
    converters={
        "consent_event_id": _identifier,
        "fan_id": _identifier,
        "effective_at": _iso_datetime,
        "source_updated_at": _iso_datetime,
    },
    target_table="fact_consent_event",
    primary_key="consent_event_id",
    foreign_keys={"fan_id": ("dim_fan", "fan_id")},
    validator=_validate_consent,
)

TICKET_ORDERS = TableContract(
    entity="ticket_orders",
    fields=(
        "order_id",
        "fan_id",
        "event_id",
        "campaign_id",
        "ordered_at",
        "quantity",
        "unit_price_cents",
        "order_status",
        "source_updated_at",
    ),
    converters={
        "order_id": _identifier,
        "fan_id": _identifier,
        "event_id": _identifier,
        "campaign_id": _identifier,
        "ordered_at": _iso_datetime,
        "quantity": _integer,
        "unit_price_cents": _integer,
        "source_updated_at": _iso_datetime,
    },
    target_table="fact_ticket_order",
    primary_key="order_id",
    foreign_keys={
        "fan_id": ("dim_fan", "fan_id"),
        "event_id": ("dim_event", "event_id"),
        "campaign_id": ("dim_campaign", "campaign_id"),
    },
    validator=_validate_order,
)

ENGAGEMENTS = TableContract(
    entity="engagements",
    fields=(
        "engagement_id",
        "fan_id",
        "campaign_id",
        "event_type",
        "occurred_at",
        "source_updated_at",
    ),
    converters={
        "engagement_id": _identifier,
        "fan_id": _identifier,
        "campaign_id": _identifier,
        "occurred_at": _iso_datetime,
        "source_updated_at": _iso_datetime,
    },
    target_table="fact_engagement",
    primary_key="engagement_id",
    foreign_keys={
        "fan_id": ("dim_fan", "fan_id"),
        "campaign_id": ("dim_campaign", "campaign_id"),
    },
    validator=_validate_engagement,
)

CONTRACTS: dict[str, TableContract] = {
    contract.entity: contract
    for contract in (EVENTS, FANS, CAMPAIGNS, CONSENTS, TICKET_ORDERS, ENGAGEMENTS)
}

ENTITY_ORDER = tuple(CONTRACTS)
