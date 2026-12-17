import unittest
from unittest.mock import patch

from interpreter.device import effective_color, encode_frame
from interpreter.errors import DeviceError
from interpreter.interpreter import LedState, Snapshot, execute
from interpreter.parser import Parser


class DeviceFrameTests(unittest.TestCase):
    def test_off_led_is_black_and_keeps_its_settings(self):
        led = LedState(is_on=False, color=(255, 64, 10), brightness=75)
        self.assertEqual(effective_color(led), (0, 0, 0))
        self.assertEqual(led.color, (255, 64, 10))
        self.assertEqual(led.brightness, 75)

    def test_brightness_rounds_each_channel_up(self):
        for brightness, expected in (
            (0, (0, 0, 0)),
            (1, (3, 1, 1)),
            (25, (64, 16, 1)),
            (50, (128, 32, 1)),
            (100, (255, 64, 1)),
        ):
            with self.subTest(brightness=brightness):
                led = LedState(is_on=True, color=(255, 64, 1), brightness=brightness)
                self.assertEqual(effective_color(led), expected)

    def test_single_red_led_is_padded_to_eight(self):
        red = LedState(is_on=True, color=(255, 0, 0))
        frame = encode_frame(Snapshot(500, (red,)))
        self.assertEqual(frame, "FFF0000" + "000000" * 7 + "\n")
        self.assertEqual(len(frame), 50)

    def test_full_frame_matches_client_example(self):
        red = LedState(is_on=True, color=(255, 0, 0))
        self.assertEqual(encode_frame(Snapshot(0, (red,) * 8)), "F" + "FF0000" * 8 + "\n")

    def test_rgb_order_and_brightness_from_interpreter(self):
        program = Parser("""leds 3;
set 0 color #010aff;
set 1 color #FFFFFF;
set 2 color #FF8000;
set 2 brightness 50%;
on all;
off 1;
""").parse()
        snapshots = []
        execute(program, snapshots.append)
        self.assertEqual(encode_frame(snapshots[0], device_leds=3), "F" + "000000" * 3 + "\n")
        self.assertEqual(encode_frame(snapshots[-1], device_leds=3), "F010AFF000000804000\n")

    def test_nine_leds_require_a_larger_device(self):
        blue = LedState(is_on=True, color=(0, 0, 255))
        snapshot = Snapshot(0, (blue,) * 9)
        with self.assertRaisesRegex(ValueError, "9.*8"):
            encode_frame(snapshot)
        self.assertEqual(encode_frame(snapshot, device_leds=16),
                         "F" + "0000FF" * 9 + "000000" * 7 + "\n")

    def test_device_size_must_be_positive(self):
        for size in (0, -1):
            with self.subTest(size=size), self.assertRaisesRegex(ValueError, "положительным"):
                encode_frame(Snapshot(0, (LedState(),)), device_leds=size)

    def test_frame_memory_error(self):
        with (
            patch("interpreter.device.effective_color", side_effect=MemoryError),
            self.assertRaisesRegex(DeviceError, "памяти для кадра"),
        ):
            encode_frame(Snapshot(0, (LedState(),)))
