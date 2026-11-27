import logging
import random
from collections.abc import Mapping
from typing import Any, cast, override

from publishers.base import BasePublisher, ClockProtocol
from constants import (
    DRONECAN_INDICATED_AIRSPEED_DTID,
    DRONECAN_INDICATED_AIRSPEED_SIGNATURE,
)
from can_utils import build_message_can_id
from dronecan import build_indicated_airspeed_payload, build_tail_byte

logger = logging.getLogger(__name__)


class IndicatedAirspeedPublisher(BasePublisher):
    """
    Broadcasts uavcan.equipment.air_data.IndicatedAirspeed updates.

    Simulates IAS between configurable min/max km/h (default 70-130 km/h).
    The value transitions smoothly (like real pitot/static readings).
    """

    def __init__(self, node_id: int, clock: ClockProtocol, config: Mapping[str, Any], priority: int = 4) -> None:
        self.node_id: int = node_id
        self.clock: ClockProtocol = clock
        self.priority: int = priority
        self.config: Mapping[str, Any] = config
        self.interval: float = float(cast(float | int | str, self.config.get('interval', 0.5)))
        self.tid: int = 0
        self.last_send: float = 0.0
        self.can_id: int = build_message_can_id(self.priority, DRONECAN_INDICATED_AIRSPEED_DTID, self.node_id)
        self._rng: random.Random = random.Random((self.node_id << 8) ^ 0x3B7D)

        # Speed range in km/h (convert to m/s internally for DroneCAN)
        self.min_ias_kmh: float = float(cast(float | int | str, self.config.get('min_ias_kmh', 70.0)))
        self.max_ias_kmh: float = float(cast(float | int | str, self.config.get('max_ias_kmh', 130.0)))

        # Smooth transition state (in m/s)
        self.current_ias_ms: float | None = None
        self.target_ias_ms: float | None = None

    def get_uptime_sec(self) -> int:
        return self.clock.get_uptime_sec()

    def _kmh_to_ms(self, kmh: float) -> float:
        return kmh * 1000.0 / 3600.0

    def _ms_to_kmh(self, ms: float) -> float:
        return ms * 3600.0 / 1000.0

    def _update_smooth_ias(self) -> float:
        min_ms = self._kmh_to_ms(self.min_ias_kmh)
        max_ms = self._kmh_to_ms(self.max_ias_kmh)

        # Initialize current value if not set
        if self.current_ias_ms is None:
            self.current_ias_ms = self._rng.uniform(min_ms, max_ms)

        # Pick new target if none or if close to existing target
        if self.target_ias_ms is None or abs(self.current_ias_ms - self.target_ias_ms) < 0.5:
            self.target_ias_ms = self._rng.uniform(min_ms, max_ms)

        # Move smoothly towards target
        # Max step per cycle: ~1-3 km/h (0.28-0.83 m/s)
        step = self._rng.uniform(0.28, 0.83)
        if self.current_ias_ms < self.target_ias_ms:
            self.current_ias_ms = min(self.target_ias_ms, self.current_ias_ms + step)
        else:
            self.current_ias_ms = max(self.target_ias_ms, self.current_ias_ms - step)

        return cast(float, self.current_ias_ms)

    @override
    def get_timeout(self, now: float) -> float:
        return max(0.0, self.interval - (now - self.last_send))

    @override
    def process(self, now: float) -> list[tuple[int, bytes]]:
        if now - self.last_send < self.interval:
            return []

        uptime_sec = self.get_uptime_sec()
        ias_ms = self._update_smooth_ias()
        ias_kmh = self._ms_to_kmh(ias_ms)

        # Small random variance for realism
        variance = self._rng.uniform(0.0, 0.5)

        payload = build_indicated_airspeed_payload(
            indicated_airspeed=ias_ms,
            indicated_airspeed_variance=variance,
        )

        # Payload is 4 bytes, fits in one CAN frame
        tail = build_tail_byte(True, True, False, self.tid)
        can_frame = payload + bytes([tail])

        logger.debug(
            f"[{uptime_sec:>6}s] TX IndicatedAirspeed tid={self.tid:>2} | "
            f"IAS={ias_kmh:.1f} km/h ({ias_ms:.2f} m/s) "
            f"variance={variance:.2f} (m/s)^2"
        )

        self.tid = (self.tid + 1) & 0x1F
        self.last_send = now
        return [(self.can_id, can_frame)]
