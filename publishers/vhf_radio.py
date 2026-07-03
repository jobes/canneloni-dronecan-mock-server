import logging
import random
from collections.abc import Mapping
from typing import Any, cast, override

from publishers.base import BasePublisher, ClockProtocol
from constants import (
    DRONECAN_VHF_FAST_STATUS_DTID,
    DRONECAN_VHF_FAST_STATUS_SIGNATURE,
    DRONECAN_VHF_FULL_STATUS_DTID,
    DRONECAN_VHF_FULL_STATUS_SIGNATURE,
)
from can_utils import build_message_can_id
from dronecan import (
    build_vhf_fast_status_payload,
    build_vhf_full_status_payload,
    build_multi_frame,
    build_tail_byte,
)

logger = logging.getLogger(__name__)


class VhfRadioPublisher(BasePublisher):
    """
    Broadcasts stork.equipment.vhf_radio.FastStatus (1.0s) and FullStatus (5.0s) updates.
    """

    def __init__(self, node_id: int, clock: ClockProtocol, config: Mapping[str, Any], priority: int = 4) -> None:
        self.node_id: int = node_id
        self.clock: ClockProtocol = clock
        self.priority: int = priority
        self.config: Mapping[str, Any] = config

        # Load from config, defaulting if missing
        self.radio_instance: int = int(config.get('radio_instance', 0))
        self.active_frequency_khz: int = int(config.get('active_frequency_khz', 118000))
        self.standby_frequency_khz: int = int(config.get('standby_frequency_khz', 121500))
        self.volume: int = int(config.get('volume', 50))
        self.squelch: int = int(config.get('squelch', 10))
        self.vox: int = int(config.get('vox', 20))
        self.intercom: int = int(config.get('intercom', 30))
        self.mic_gain: list[int] = list(config.get('mic_gain', [50, 60]))
        self.active_station_name: str = str(config.get('active_station_name', "COM1 ACT"))
        self.standby_station_name: str = str(config.get('standby_station_name', "COM1 STB"))

        # In-memory states not direct from config defaults but influenced by action
        self.dual_active: bool = False
        self.ptt_active: bool = False

        self.fast_interval: float = float(cast(float | int | str, config.get('fast_interval', 1.0)))
        self.full_interval: float = float(cast(float | int | str, config.get('full_interval', 5.0)))


        self.fast_tid: int = 0
        self.full_tid: int = 0

        self.last_fast_send: float = 0.0
        self.last_full_send: float = 0.0

        self.fast_can_id: int = build_message_can_id(self.priority, DRONECAN_VHF_FAST_STATUS_DTID, self.node_id)
        self.full_can_id: int = build_message_can_id(self.priority, DRONECAN_VHF_FULL_STATUS_DTID, self.node_id)

        self._rng: random.Random = random.Random((self.node_id << 8) ^ 0x9A4D)

    def get_uptime_sec(self) -> int:
        return self.clock.get_uptime_sec()

    @override
    def get_timeout(self, now: float) -> float:
        timeout_fast = max(0.0, self.fast_interval - (now - self.last_fast_send))
        timeout_full = max(0.0, self.full_interval - (now - self.last_full_send))
        return min(timeout_fast, timeout_full)

    def _generate_flags(self) -> int:
        flags = 0
        if self._rng.choice([True, False]):
            flags |= 1  # FLAG_TX
        if self._rng.choice([True, False]):
            flags |= 2  # FLAG_RX
        if self.dual_active:
            flags |= 4  # FLAG_DUAL_ACTIVE
        if self._rng.choice([True, False]):
            flags |= 8  # FLAG_GENERAL_ERROR
        return flags

    @override
    def process(self, now: float) -> list[tuple[int, bytes]]:
        frames: list[tuple[int, bytes]] = []

        # Fast Status
        if now - self.last_fast_send >= self.fast_interval:
            uptime_sec = self.get_uptime_sec()
            flags = self._generate_flags()
            payload = build_vhf_fast_status_payload(
                radio_instance=self.radio_instance,
                flags=flags,
            )
            # Fits in one frame (<=7 bytes of payload)
            if len(payload) <= 7:
                tail = build_tail_byte(True, True, False, self.fast_tid)
                can_frames = [payload + bytes([tail])]
            else:
                can_frames = build_multi_frame(payload, DRONECAN_VHF_FAST_STATUS_SIGNATURE, self.fast_tid)

            logger.debug(
                f"[{uptime_sec:>6}s] TX VHF FastStatus tid={self.fast_tid:>2} | "
                f"instance={self.radio_instance} flags={flags}"
            )
            frames.extend((self.fast_can_id, fd) for fd in can_frames)
            self.fast_tid = (self.fast_tid + 1) & 0x1F
            self.last_fast_send = now

        # Full Status
        if now - self.last_full_send >= self.full_interval:
            uptime_sec = self.get_uptime_sec()
            flags = self._generate_flags()
            payload = build_vhf_full_status_payload(
                radio_instance=self.radio_instance,
                active_frequency_khz=self.active_frequency_khz,
                standby_frequency_khz=self.standby_frequency_khz,
                flags=flags,
                volume=self.volume,
                squelch=self.squelch,
                vox=self.vox,
                intercom=self.intercom,
                mic_gain=self.mic_gain,
                active_station_name=self.active_station_name,
                standby_station_name=self.standby_station_name,
            )
            if len(payload) <= 7:
                tail = build_tail_byte(True, True, False, self.full_tid)
                can_frames = [payload + bytes([tail])]
            else:
                can_frames = build_multi_frame(payload, DRONECAN_VHF_FULL_STATUS_SIGNATURE, self.full_tid)

            logger.debug(
                f"[{uptime_sec:>6}s] TX VHF FullStatus tid={self.full_tid:>2} | "
                f"instance={self.radio_instance} active={self.active_frequency_khz} "
                f"standby={self.standby_frequency_khz} flags={flags} volume={self.volume} "
                f"squelch={self.squelch} vox={self.vox} intercom={self.intercom} "
                f"mic_gain={self.mic_gain} active_name={self.active_station_name} "
                f"standby_name={self.standby_station_name}"
            )
            frames.extend((self.full_can_id, fd) for fd in can_frames)
            self.full_tid = (self.full_tid + 1) & 0x1F
            self.last_full_send = now

        return frames
