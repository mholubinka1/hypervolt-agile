from __future__ import annotations

import logging.config
import math
from datetime import datetime, timedelta
from logging import Logger, getLogger

from common.constants import APP_NAME, ELECTRICITY_VAT_RATE, SESSION_CLOCK_OFFSET_MINS
from common.logging import config
from common.model import ChargeSession, Price

logging.config.dictConfig(config)
logger: Logger = getLogger(APP_NAME)


class ScheduleBuilder:
    def __init__(self, duration_hrs: float, limit_exc_vat: float) -> None:
        _periods = duration_hrs * 2  # Octopus prices are half-hourly
        self._charging_periods = (
            round(_periods)
            if math.isclose(_periods, round(_periods), abs_tol=1e-9)
            else math.ceil(_periods)
        )
        self._limit_exc_vat = limit_exc_vat

    def update_limit(self, limit_exc_vat: float) -> None:
        self._limit_exc_vat = limit_exc_vat

    def build(self, prices: list[Price]) -> tuple[list[ChargeSession], float | None]:
        _lowest_prices = self._select_cheapest(prices)
        if len(_lowest_prices) < self._charging_periods:
            logger.warning(
                f"Insufficient number of periods under the price limit to provide a full charge. Expected total charging time: {len(_lowest_prices) / 2} hours."
            )
        _average_schedule_price = (
            sum(p.value_exc_vat for p in _lowest_prices)
            / len(_lowest_prices)
            * ELECTRICITY_VAT_RATE
            / 100
            if _lowest_prices
            else None
        )
        return self._merge_periods(_lowest_prices), _average_schedule_price

    def _select_cheapest(self, prices: list[Price]) -> list[Price]:
        _filtered = [p for p in prices if p.value_exc_vat < self._limit_exc_vat]
        _sorted = sorted(_filtered, key=lambda p: p.value_exc_vat)
        return _sorted[: self._charging_periods]

    def _merge_periods(self, price_periods: list[Price]) -> list[ChargeSession]:
        if not price_periods:
            return []
        _sorted = sorted(price_periods, key=lambda p: p.valid_from)
        _groups: list[tuple[datetime, datetime, list[Price]]] = []
        _current_start = _sorted[0].valid_from
        _current_end = _sorted[0].valid_to
        _current_prices = [_sorted[0]]

        for period in _sorted[1:]:
            if _current_end == period.valid_from:
                _current_end = period.valid_to
                _current_prices.append(period)
            else:
                _groups.append((_current_start, _current_end, _current_prices))
                _current_start = period.valid_from
                _current_end = period.valid_to
                _current_prices = [period]
        _groups.append((_current_start, _current_end, _current_prices))

        _offset = timedelta(minutes=SESSION_CLOCK_OFFSET_MINS)
        return [
            ChargeSession(
                start=start + _offset,
                end=end - _offset,
                average_price_per_kwh=sum(p.value_exc_vat for p in prices)
                / len(prices)
                * ELECTRICITY_VAT_RATE
                / 100,
            )
            for start, end, prices in _groups
        ]
