from __future__ import annotations

import logging.config
import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from logging import Logger, getLogger
from zoneinfo import ZoneInfo

import httpx
from common.constants import APP_NAME
from common.decorator import retry
from common.exceptions import APIError, NullValueError
from common.logging import config
from common.model import Price

logging.config.dictConfig(config)
logger: Logger = getLogger(APP_NAME)

PRODUCT_CODE_REGEX = "^[A-Z]-[0-9A-Z]+-(?P<product_code>[A-Z0-9-]+)-[A-Z]$"
SUPPORTED_PRODUCT_PREFIXES = ("AGILE-", "GO-")
HALF_HOUR = timedelta(minutes=30)


@dataclass
class Product:
    tariff_code: str
    valid_from: datetime
    valid_to: datetime | None


class OctopusClient:
    _api_key: str
    _account_number: str
    _base_url: str = "https://api.octopus.energy/v1/"

    postcode: str
    _active_product: str
    _active_tariff: str

    def __init__(self, api_key: str, account_number: str) -> None:
        self._api_key = api_key
        self._account_number = account_number
        self._client = httpx.AsyncClient(auth=(api_key, ""), follow_redirects=True)
        self.postcode = ""
        self._active_product = ""
        self._active_tariff = ""

    @classmethod
    async def create(cls, api_key: str, account_number: str) -> OctopusClient:
        instance = cls(api_key, account_number)
        await instance._get_active_tariff()
        return instance

    async def close(self) -> None:
        await self._client.aclose()

    def _get_price_period(self) -> tuple[datetime, datetime]:
        _uk_tz = ZoneInfo("Europe/London")
        _utc_tz = ZoneInfo("UTC")

        _day_after_tomorrow = (datetime.now(_uk_tz) + timedelta(days=2)).date()
        _period_to = datetime.combine(_day_after_tomorrow, time(23, 0), tzinfo=_uk_tz)

        return datetime.now(_utc_tz), _period_to.astimezone(_utc_tz)

    def _find_active_tariff(
        self, electricity_meter_points: list[dict]
    ) -> tuple[str, str]:
        if len(electricity_meter_points) > 1:
            raise NotImplementedError("Unable to handle multiple MPANs.")

        _meters = electricity_meter_points[0].get("meters", None)
        if not _meters:
            raise ValueError("Meter Serial Number information not available.")
        if len(_meters) == 0:
            raise ValueError("Meter Serial Number information not available.")
        if len(_meters) > 1:
            raise NotImplementedError("Unable to handle multiple SNs per MPAN.")

        _agreements_json = electricity_meter_points[0]["agreements"]
        _products = [
            Product(
                tariff_code=a["tariff_code"].upper(),
                valid_from=datetime.fromisoformat(a["valid_from"]),
                valid_to=(
                    None
                    if not a.get("valid_to", None)
                    else datetime.fromisoformat(a["valid_to"])
                ),
            )
            for a in _agreements_json
        ]

        _now = datetime.now(ZoneInfo("UTC"))
        _products = [
            p
            for p in _products
            if p.valid_from <= _now and (p.valid_to is None or p.valid_to > _now)
        ]
        if len(_products) == 0:
            raise ValueError(
                f"Agreements list contains no currently active agreement: {_agreements_json}"
            )

        _active_product = max(_products, key=lambda p: p.valid_from)
        _active_tariff_code = _active_product.tariff_code
        _product_code_match = re.search(PRODUCT_CODE_REGEX, _active_tariff_code)
        if not _product_code_match:
            raise NullValueError(
                f"Active product must have a product code: {_active_tariff_code}"
            )
        _active_product_code = _product_code_match.groupdict()["product_code"]
        if not _active_product_code.startswith(SUPPORTED_PRODUCT_PREFIXES):
            raise ValueError(
                f"Only compatible with Agile and Go tariffs, not {_active_tariff_code}"
            )
        return _active_product_code, _active_tariff_code

    @retry()
    async def _get_active_tariff(self) -> None:
        _api_endpoint = self._base_url + f"accounts/{self._account_number}"
        _response = None
        try:
            _response = await self._client.get(url=_api_endpoint, timeout=10)
            _response.raise_for_status()
            _response_json = _response.json()

            _properties = next(iter(_response_json.get("properties", None)), None)
            if _properties is None:
                raise APIError("Failed to retrieve Account properties.")

            self.postcode = re.sub(r"\s", "", _properties.get("postcode", None))

            _electricity_meter_information = _properties.get(
                "electricity_meter_points", None
            )
            self._active_product, self._active_tariff = self._find_active_tariff(
                _electricity_meter_information
            )
        except Exception as e:
            if _response and _response.status_code != 200:
                _response_json = _response.json()
                raise APIError(_response_json)
            raise APIError(f"Failed to fetch account/meter information: {e}.") from e

    def _to_upcoming_prices_list(
        self, results: list[dict], period_from: datetime
    ) -> list[Price]:
        return [
            _slot
            for r in results
            for _slot in self._to_half_hour_slots(
                value_exc_vat=r["value_exc_vat"],
                valid_from=datetime.fromisoformat(r["valid_from"]),
                valid_to=datetime.fromisoformat(r["valid_to"]),
            )
            if _slot.valid_to > period_from
        ]

    def _to_half_hour_slots(
        self, value_exc_vat: float, valid_from: datetime, valid_to: datetime
    ) -> list[Price]:
        # Go publishes long windows; scheduling assumes one Price per half-hour.
        _slots = []
        _slot_start = valid_from
        while _slot_start < valid_to:
            _slot_end = min(_slot_start + HALF_HOUR, valid_to)
            _slots.append(Price(value_exc_vat, _slot_start, _slot_end))
            _slot_start = _slot_end
        return _slots

    def _soonest_first(self, prices: list[Price]) -> list[Price]:
        # ScheduleBuilder breaks price ties by input order, and Go windows all share
        # one price, so this makes it favour the nearer window.
        return sorted(prices, key=lambda p: p.valid_from)

    @retry()
    async def get_upcoming_prices(self) -> list[Price]:
        await self._get_active_tariff()
        _api_endpoint = (
            self._base_url
            + f"products/{self._active_product}/electricity-tariffs/{self._active_tariff}/standard-unit-rates/"
        )
        _response = None
        _period_from, _period_to = self._get_price_period()
        _params = {
            "period_from": _period_from.isoformat().replace("+00:00", "Z"),
            "period_to": _period_to.isoformat().replace("+00:00", "Z"),
        }
        logger.debug(
            f"Fetching Octopus prices from {_period_from.isoformat()} to {_period_to.isoformat()}."
        )
        try:
            _response = await self._client.get(
                url=_api_endpoint,
                params=_params,
                timeout=10,
            )
            _response.raise_for_status()
            _response_json = _response.json()

            _prices = self._to_upcoming_prices_list(
                _response_json["results"], _period_from
            )
            _next = _response_json["next"]

            _page_remaining = True
            while _page_remaining:
                if not _next:
                    break
                _next, _response = await self._get_next_price_page(_next)
                _prices.extend(
                    self._to_upcoming_prices_list(
                        _response.json()["results"], _period_from
                    )
                )
                _page_remaining = bool(_next)

            logger.debug(f"Retrieved {len(_prices)} Octopus price periods.")
            return self._soonest_first(_prices)

        except Exception as e:
            if _response and _response.status_code != 200:
                _response_json = _response.json()
                raise APIError(_response_json)
            raise APIError(f"Failed to fetch upcoming Octopus prices: {e}.") from e

    @retry()
    async def _get_next_price_page(self, url: str) -> tuple[str | None, httpx.Response]:
        _response = None
        try:
            _response = await self._client.get(url=url, timeout=10)
            _response.raise_for_status()
            _response_json = _response.json()
            return _response_json["next"], _response
        except Exception as e:
            if _response and _response.status_code != 200:
                _response_json = _response.json()
                raise APIError(_response_json)
            raise APIError(
                f"Failed to fetch next page of upcoming Octopus prices: {e}."
            ) from e
