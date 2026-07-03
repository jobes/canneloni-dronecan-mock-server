import unittest
from bit_packing import BitWriter
from bit_reader import BitReader
from publishers.vhf_radio import VhfRadioPublisher
from services.vhf_action import VhfRadioActionHandler
from can_utils import parse_can_id, ParsedServiceCanId
from tests.test_publishers import FakeClock


class TestVhfRadio(unittest.TestCase):
    def test_bit_reader_writer_roundtrip(self) -> None:
        bw = BitWriter()
        bw.write_unsigned(123, 8)
        bw.write_unsigned(5, 3)
        bw.write_unsigned(18, 5)
        bw.write_signed(-4, 6)
        data = bw.get_bytes()

        br = BitReader(data)
        self.assertEqual(br.read_unsigned(8), 123)
        self.assertEqual(br.read_unsigned(3), 5)
        self.assertEqual(br.read_unsigned(5), 18)
        self.assertEqual(br.read_signed(6), -4)

    def test_vhf_radio_publisher(self) -> None:
        clock = FakeClock()
        config = {
            'radio_instance': 1,
            'active_frequency_khz': 120000,
            'standby_frequency_khz': 130000,
            'volume': 80,
            'squelch': 15,
            'vox': 25,
            'intercom': 35,
            'mic_gain': [40, 50],
            'active_station_name': "ACT_STATION",
            'standby_station_name': "STB_STATION",
        }
        pub = VhfRadioPublisher(node_id=3, clock=clock, config=config, priority=4)

        # Nothing is sent immediately if last send is 0.0 and now is 0.0
        self.assertEqual(pub.process(clock.now()), [])

        # Advance clock to 1.0s to trigger FastStatus
        clock.advance(1.0)
        frames = pub.process(clock.now())
        # FastStatus should be sent
        self.assertEqual(len(frames), 1)
        can_id, frame = frames[0]
        parsed = parse_can_id(can_id)
        self.assertEqual(parsed['message_type_id'], 20122)

        # Decode FastStatus
        br_fast = BitReader(frame[:-1])
        self.assertEqual(br_fast.read_unsigned(2), 1) # radio_instance
        # flags byte
        flags = br_fast.read_unsigned(8)
        # FLAG_DUAL_ACTIVE should not be set (4)
        self.assertEqual(flags & 4, 0)

        # Advance to 5.0s to trigger FullStatus and FastStatus together
        clock.advance(4.0)
        frames = pub.process(clock.now())
        # Should contain 1 frame of FastStatus and 6 frames of FullStatus
        self.assertEqual(len(frames), 7)
        type_ids = {parse_can_id(cid)['message_type_id'] for cid, _ in frames}
        self.assertTrue(20122 in type_ids)
        self.assertTrue(20123 in type_ids)

        # Reassemble FullStatus multi-frame payload
        full_frames = [f for cid, f in frames if parse_can_id(cid)['message_type_id'] == 20123]
        self.assertEqual(len(full_frames), 6)
        full_data = b"".join(f[:-1] for f in full_frames)
        payload = full_data[2:] # Strip 2-byte CRC prefix

        # Let's decode it using BitReader
        br = BitReader(payload)

        self.assertEqual(br.read_unsigned(2), 1) # radio_instance
        self.assertEqual(br.read_unsigned(18), 120000) # active freq
        self.assertEqual(br.read_unsigned(18), 130000) # standby freq
        br.read_unsigned(8) # flags
        self.assertEqual(br.read_unsigned(7), 80) # volume
        self.assertEqual(br.read_unsigned(7), 15) # squelch
        self.assertEqual(br.read_unsigned(7), 25) # vox
        self.assertEqual(br.read_unsigned(7), 35) # intercom
        # mic_gain array
        gain_len = br.read_unsigned(4)
        self.assertEqual(gain_len, 2)
        self.assertEqual(br.read_unsigned(7), 40)
        self.assertEqual(br.read_unsigned(7), 50)
        # active name
        name_len = br.read_unsigned(5)
        name_bytes = bytearray()
        for _ in range(name_len):
            name_bytes.append(br.read_unsigned(8))
        self.assertEqual(name_bytes.decode(), "ACT_STATION")
        # standby name (TAO applies, read until end)
        stb_bytes = bytearray()
        while br.offset + 8 <= len(br.bit_string):
            stb_bytes.append(br.read_unsigned(8))
        self.assertEqual(stb_bytes.decode(), "STB_STATION")

    def test_vhf_radio_action_handler(self) -> None:
        clock = FakeClock()
        config = {
            'radio_instance': 1,
            'active_frequency_khz': 120000,
            'standby_frequency_khz': 130000,
            'volume': 80,
            'squelch': 15,
            'vox': 25,
            'intercom': 35,
            'mic_gain': [40, 50],
            'active_station_name': "ACT_STATION",
            'standby_station_name': "STB_STATION",
        }
        pub = VhfRadioPublisher(node_id=3, clock=clock, config=config, priority=4)
        handler = VhfRadioActionHandler(node_id=3)
        handler.vhf_publisher = pub

        # Test ACTION_FLIP (1)
        # Request structure:
        # radio_instance (8)
        # action (8)
        # level (7)
        # index (3)
        # frequency_khz (18)
        # frequency_name (TAO)
        bw = BitWriter()
        bw.write_unsigned(1, 2) # radio_instance
        bw.write_unsigned(1, 4) # action ACTION_FLIP
        bw.write_unsigned(0, 7) # level
        bw.write_unsigned(0, 3) # index
        bw.write_unsigned(0, 18) # frequency_khz
        # no frequency_name

        parsed_req: ParsedServiceCanId = {
            'is_service': True,
            'priority': 4,
            'service_type_id': 221,
            'request_not_response': True,
            'dest_node_id': 3,
            'source_node_id': 99,
        }

        resp = handler.handle_request(parsed_req, bw.get_bytes(), req_tid=12, req_prio=4, uptime_sec=10)
        self.assertEqual(len(resp), 1)
        resp_cid, resp_frame = resp[0]
        parsed_resp = parse_can_id(resp_cid)
        self.assertFalse(parsed_resp['request_not_response'])
        self.assertEqual(resp_frame[0], 0) # STATUS_OK

        # Verify swap
        self.assertEqual(pub.active_frequency_khz, 130000)
        self.assertEqual(pub.standby_frequency_khz, 120000)
        self.assertEqual(pub.active_station_name, "STB_STATION")
        self.assertEqual(pub.standby_station_name, "ACT_STATION")

        # Test ACTION_SET_STANDBY_FREQ (5)
        bw = BitWriter()
        bw.write_unsigned(1, 2)
        bw.write_unsigned(5, 4) # ACTION_SET_STANDBY_FREQ
        bw.write_unsigned(0, 7)
        bw.write_unsigned(0, 3)
        bw.write_unsigned(121500, 18)
        for char in "NEW_STB".encode():
            bw.write_unsigned(char, 8)

        resp = handler.handle_request(parsed_req, bw.get_bytes(), req_tid=13, req_prio=4, uptime_sec=11)
        self.assertEqual(resp[0][1][0], 0) # STATUS_OK
        self.assertEqual(pub.standby_frequency_khz, 121500)
        self.assertEqual(pub.standby_station_name, "NEW_STB")

        # Test ACTION_SET_MIC_GAIN (11)
        bw = BitWriter()
        bw.write_unsigned(1, 2)
        bw.write_unsigned(11, 4) # ACTION_SET_MIC_GAIN
        bw.write_unsigned(75, 7) # level
        bw.write_unsigned(1, 3) # index
        bw.write_unsigned(0, 18)

        resp = handler.handle_request(parsed_req, bw.get_bytes(), req_tid=14, req_prio=4, uptime_sec=12)
        self.assertEqual(resp[0][1][0], 0) # STATUS_OK
        self.assertEqual(pub.mic_gain[1], 75)
