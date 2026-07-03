import logging
import struct
from typing import override, Any

from services.base import BaseServiceHandler
from constants import DRONECAN_VHF_ACTION_DTID, DRONECAN_VHF_ACTION_SIGNATURE
from can_utils import ParsedServiceCanId, build_service_can_id
from dronecan import build_multi_frame, build_tail_byte
from bit_reader import BitReader

logger = logging.getLogger(__name__)


class VhfRadioActionHandler(BaseServiceHandler):
    """
    Handles stork.equipment.vhf_radio.Action service requests.
    """

    def __init__(self, node_id: int) -> None:
        self.node_id: int = node_id
        self.vhf_publisher: Any = None  # Injected by node.py

    @override
    def handle_request(
        self, 
        parsed: ParsedServiceCanId,
        request_payload: bytes, 
        req_tid: int, 
        req_prio: int, 
        uptime_sec: int
    ) -> list[tuple[int, bytes]]:
        requester = parsed['source_node_id']
        logger.info(f"[{uptime_sec:>6}s] RX VHF Action from node {requester} (tid={req_tid})")

        status = 1  # Default to STATUS_ERROR

        if self.vhf_publisher is None:
            logger.error("VhfRadioPublisher not linked to VhfRadioActionHandler")
            status = 1
        else:
            try:
                # Deserialize request
                # Fields:
                # 1. radio_instance: uint2
                # 2. action: uint4
                # 3. level: uint7
                # 4. index: uint3
                # 5. frequency_khz: uint18
                # 6. frequency_name: uint8[<=20] (TAO applies, no length prefix)
                reader = BitReader(request_payload)
                radio_instance = reader.read_unsigned(2)
                action = reader.read_unsigned(4)
                level = reader.read_unsigned(7)
                index = reader.read_unsigned(3)
                frequency_khz = reader.read_unsigned(18)

                # Read remaining bits as ASCII frequency name
                name_bytes = bytearray()
                while reader.offset + 8 <= len(reader.bit_string):
                    name_bytes.append(reader.read_unsigned(8))
                frequency_name = name_bytes.decode('ascii', errors='ignore')

                logger.debug(
                    f"Parsed VHF Action: instance={radio_instance} action={action} "
                    f"level={level} index={index} freq_khz={frequency_khz} name={frequency_name}"
                )

                if radio_instance != self.vhf_publisher.radio_instance:
                    logger.warning(
                        f"VHF Action radio_instance mismatch: expected {self.vhf_publisher.radio_instance}, got {radio_instance}"
                    )
                    status = 1
                else:
                    # Apply action to in-memory state
                    # ACTION_FLIP = 1
                    # ACTION_DUAL_TOGGLE = 2
                    # ACTION_PTT_ON = 3
                    # ACTION_PTT_OFF = 4
                    # ACTION_SET_STANDBY_FREQ = 5
                    # ACTION_SET_ACTIVE_FREQ = 6
                    # ACTION_SET_VOLUME = 7
                    # ACTION_SET_SQUELCH = 8
                    # ACTION_SET_VOX = 9
                    # ACTION_SET_INTERCOM = 10
                    # ACTION_SET_MIC_GAIN = 11
                    if action == 1:  # ACTION_FLIP
                        temp_freq = self.vhf_publisher.active_frequency_khz
                        self.vhf_publisher.active_frequency_khz = self.vhf_publisher.standby_frequency_khz
                        self.vhf_publisher.standby_frequency_khz = temp_freq

                        temp_name = self.vhf_publisher.active_station_name
                        self.vhf_publisher.active_station_name = self.vhf_publisher.standby_station_name
                        self.vhf_publisher.standby_station_name = temp_name
                        logger.info("Executed ACTION_FLIP (swapped active/standby frequencies & names)")
                        status = 0
                    elif action == 2:  # ACTION_DUAL_TOGGLE
                        self.vhf_publisher.dual_active = not self.vhf_publisher.dual_active
                        logger.info(f"Executed ACTION_DUAL_TOGGLE (dual_active={self.vhf_publisher.dual_active})")
                        status = 0
                    elif action == 3:  # ACTION_PTT_ON
                        self.vhf_publisher.ptt_active = True
                        logger.info("Executed ACTION_PTT_ON")
                        status = 0
                    elif action == 4:  # ACTION_PTT_OFF
                        self.vhf_publisher.ptt_active = False
                        logger.info("Executed ACTION_PTT_OFF")
                        status = 0
                    elif action == 5:  # ACTION_SET_STANDBY_FREQ
                        self.vhf_publisher.standby_frequency_khz = frequency_khz
                        if frequency_name:
                            self.vhf_publisher.standby_station_name = frequency_name
                        logger.info(f"Executed ACTION_SET_STANDBY_FREQ: {frequency_khz} khz, name: {frequency_name}")
                        status = 0
                    elif action == 6:  # ACTION_SET_ACTIVE_FREQ
                        self.vhf_publisher.active_frequency_khz = frequency_khz
                        if frequency_name:
                            self.vhf_publisher.active_station_name = frequency_name
                        logger.info(f"Executed ACTION_SET_ACTIVE_FREQ: {frequency_khz} khz, name: {frequency_name}")
                        status = 0
                    elif action == 7:  # ACTION_SET_VOLUME
                        self.vhf_publisher.volume = level
                        logger.info(f"Executed ACTION_SET_VOLUME: {level}%")
                        status = 0
                    elif action == 8:  # ACTION_SET_SQUELCH
                        self.vhf_publisher.squelch = level
                        logger.info(f"Executed ACTION_SET_SQUELCH: {level}%")
                        status = 0
                    elif action == 9:  # ACTION_SET_VOX
                        self.vhf_publisher.vox = level
                        logger.info(f"Executed ACTION_SET_VOX: {level}%")
                        status = 0
                    elif action == 10:  # ACTION_SET_INTERCOM
                        self.vhf_publisher.intercom = level
                        logger.info(f"Executed ACTION_SET_INTERCOM: {level}%")
                        status = 0
                    elif action == 11:  # ACTION_SET_MIC_GAIN
                        if 0 <= index < 8:
                            while len(self.vhf_publisher.mic_gain) <= index:
                                self.vhf_publisher.mic_gain.append(0)
                            self.vhf_publisher.mic_gain[index] = level
                            logger.info(f"Executed ACTION_SET_MIC_GAIN: index={index} level={level}%")
                            status = 0
                        else:
                            logger.warning(f"ACTION_SET_MIC_GAIN invalid index: {index}")
                            status = 1
                    else:
                        logger.warning(f"Unknown VHF Action: {action}")
                        status = 1
            except Exception as e:
                logger.exception("Failed to process VHF Action request payload")
                status = 1

        resp_payload = struct.pack('B', status)
        resp_can_id = build_service_can_id(
            req_prio, DRONECAN_VHF_ACTION_DTID, False, requester, self.node_id
        )

        if len(resp_payload) <= 7:
            tail = build_tail_byte(True, True, False, req_tid)
            can_frames = [resp_payload + bytes([tail])]
        else:
            can_frames = build_multi_frame(
                resp_payload, DRONECAN_VHF_ACTION_SIGNATURE, req_tid
            )

        logger.info(f"[{uptime_sec:>6}s] TX VHF Action Response → node {requester} status={status}")
        return [(resp_can_id, fd) for fd in can_frames]
