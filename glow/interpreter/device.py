import os
import select
import sys
import termios
import time
import tty
from contextlib import suppress

from .ast_nodes import Program
from .errors import DeviceError
from .interpreter import Interpreter, LedState, Snapshot

DEFAULT_DEVICE_LEDS = 8
STARTUP_WAIT = 2.0


def effective_color(led: LedState) -> tuple[int, int, int]:
    if not led.is_on:
        return (0, 0, 0)

    def scale(component: int) -> int:
        return (component * led.brightness + 99) // 100

    red, green, blue = led.color
    return scale(red), scale(green), scale(blue)


def _check_capacity(count: int, device_leds: int) -> None:
    if device_leds <= 0:
        raise ValueError("Количество светодиодов устройства должно быть положительным")
    if 6 * device_leds + 2 > sys.maxsize:
        raise ValueError("Слишком большой размер кадра устройства")
    if count > device_leds:
        raise ValueError(
            f"В программе объявлено {count} светодиодов, устройство поддерживает {device_leds}"
        )


def encode_frame(snapshot: Snapshot, device_leds: int = DEFAULT_DEVICE_LEDS) -> str:
    count = len(snapshot.leds)
    _check_capacity(count, device_leds)
    try:
        colors = []
        for led in snapshot.leds:
            red, green, blue = effective_color(led)
            colors.append(f"{red:02X}{green:02X}{blue:02X}")
        padding = "000000" * (device_leds - count)
        return "F" + "".join(colors) + padding + "\n"
    except MemoryError:
        raise DeviceError("Недостаточно памяти для кадра устройства") from None


class SerialDevice:

    def __init__(self, port: str, timeout: float = 1.0):
        self.port = port
        self.timeout = timeout
        self._fd = None
        self._original = None

    def __enter__(self):
        self._fd = os.open(self.port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            self._configure()
            deadline = time.monotonic() + STARTUP_WAIT
            with suppress(TimeoutError):
                while self._read_response(deadline) != b"READY":
                    pass
            termios.tcflush(self._fd, termios.TCIFLUSH)
        except BaseException:
            self.close()
            raise
        return self

    def _configure(self) -> None:
        try:
            self._original = termios.tcgetattr(self._fd)
            tty.setraw(self._fd, termios.TCSANOW)
            settings = termios.tcgetattr(self._fd)
            settings[2] = termios.CLOCAL | termios.CREAD | termios.CS8
            settings[4] = settings[5] = termios.B115200
            termios.tcsetattr(self._fd, termios.TCSANOW, settings)
        except termios.error as error:
            raise DeviceError(f"Не удалось настроить порт {self.port}: {error}") from error

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def close(self) -> None:
        if self._fd is not None:
            if self._original is not None:
                with suppress(termios.error):
                    termios.tcsetattr(self._fd, termios.TCSANOW, self._original)
            os.close(self._fd)
            self._fd = None
            self._original = None

    def _read_response(self, deadline: float) -> bytes:
        response = bytearray()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self._fd], [], [], remaining)[0]:
                message = bytes(response).removesuffix(b"\r")
                if message in (b"READY", b"OK", b"ERR"):
                    return message
                raise TimeoutError(f"Истекло время ожидания ответа от {self.port}")
            char = os.read(self._fd, 1)
            if not char:
                raise ConnectionError(f"Устройство {self.port} отключено")
            if char == b"\n":
                return bytes(response).removesuffix(b"\r")
            response.extend(char)

    def send_frame(self, frame: str) -> None:
        if self._fd is None:
            raise DeviceError("Порт закрыт")

        data = memoryview(frame.encode("ascii"))
        deadline = time.monotonic() + self.timeout
        while data:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([], [self._fd], [], remaining)[1]:
                raise TimeoutError(f"Истекло время отправки кадра в {self.port}")
            written = os.write(self._fd, data)
            if not written:
                raise ConnectionError(f"Устройство {self.port} отключено")
            data = data[written:]

        deadline = time.monotonic() + self.timeout
        response = self._read_response(deadline)
        if response == b"READY":
            response = self._read_response(deadline)
        if response == b"ERR":
            raise DeviceError("Устройство отклонило кадр (ERR)")
        if response != b"OK":
            raise DeviceError(f"Неизвестный ответ устройства: {response!r}")


def run_device(program: Program, port: str, device_leds: int = DEFAULT_DEVICE_LEDS) -> int:
    interpreter = Interpreter(program)
    _check_capacity(interpreter.led_count, device_leds)

    with SerialDevice(port) as device:
        deadline = 0.0

        def send_snapshot(snapshot: Snapshot) -> None:
            nonlocal deadline
            frame = encode_frame(snapshot, device_leds)
            deadline = time.monotonic()
            device.send_frame(frame)

        def wait(delay_ms: int) -> None:
            nonlocal deadline
            deadline += delay_ms / 1000
            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)

        return interpreter.run(send_snapshot, wait)
