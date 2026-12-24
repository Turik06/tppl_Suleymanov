import unittest

from . import protocol
from .packets import packet


class ProtocolTests(unittest.TestCase):
    def test_packet_sizes(self):
        self.assertEqual(protocol.TEMP_PRESSURE.packet_size, 15)
        self.assertEqual(protocol.ACCEL.packet_size, 21)

    def test_wrong_length_even_with_correct_checksum(self):
        for sensor in (protocol.TEMP_PRESSURE, protocol.ACCEL):
            for size in (0, sensor.packet_size - 1, sensor.packet_size + 1):
                with self.subTest(port=sensor.port, size=size):
                    self.assertIsNone(sensor.parse(bytes(size)))

    def test_reject_corrupted_payload(self):
        data = bytearray(packet(">Qiii", 123, -1, 2, 3))
        data[8] ^= 1
        self.assertIsNone(protocol.ACCEL.parse(data))
