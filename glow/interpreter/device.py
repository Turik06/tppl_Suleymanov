import math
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
DEFAULT_BAUDRATE = 115200
DEFAULT_STARTUP_WAIT = 2.0
DEFAULT_TIMEOUT = 2.0
STARTUP_QUIET_TIME = 0.2
BAUD_RATES = {
    9600: termios.B9600,
    19200: termios.B19200,
    38400: termios.B38400,
    57600: termios.B57600,
    115200: termios.B115200,
}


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
    # Обмен с Arduino адаптирован из DeviceConnection и DeviceBackend
    # https://github.com/Spa12andSp10/tppl_pleskunov/blob/32dc7dd/glow/interpreter/cli.py
    # https://github.com/asutenshi/tppl_shishkin/blob/542918f/glow/interpreter/device.py

    def __init__(
        self, port: str, timeout: float = DEFAULT_TIMEOUT, *,
        baudrate: int = DEFAULT_BAUDRATE, startup_wait: float = DEFAULT_STARTUP_WAIT,
    ):
        if baudrate not in BAUD_RATES:
            raise ValueError(f"Неподдерживаемая скорость порта: {baudrate}")
        if not math.isfinite(startup_wait) or startup_wait < 0:
            raise ValueError("--startup-wait должен быть конечным неотрицательным числом")
        self.port = port
        self.timeout = timeout
        self.baudrate = baudrate
        self.startup_wait = startup_wait
        self._stream = None
        self._original = None

    def __enter__(self):
        self._stream = open(
            self.port, "r+b", buffering=0,
            opener=lambda path, flags: os.open(path, flags | os.O_NOCTTY),
        )
        try:
            self._configure()
            self._drain_startup()
        except BaseException:
            self.close()
            raise
        return self

    def _configure(self) -> None:
        try:
            self._original = termios.tcgetattr(self._stream)
            tty.setraw(self._stream, termios.TCSANOW)
            settings = termios.tcgetattr(self._stream)
            settings[2] &= ~(termios.PARENB | termios.CSTOPB | termios.CRTSCTS)
            settings[2] |= termios.CS8 | termios.CLOCAL | termios.CREAD
            settings[4] = settings[5] = BAUD_RATES[self.baudrate]
            termios.tcsetattr(self._stream, termios.TCSANOW, settings)
        except termios.error as error:
            raise DeviceError(f"Не удалось настроить порт {self.port}: {error}") from error

    def _drain_startup(self) -> None:
        # После первых данных ждём тишины в порту перед начальным кадром.
        wait = self.startup_wait
        while wait > 0 and select.select([self._stream], [], [], wait)[0]:
            if not self._stream.read(1024):
                raise ConnectionError(f"Устройство {self.port} отключено")
            wait = STARTUP_QUIET_TIME

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def close(self) -> None:
        if self._stream is not None:
            if self._original is not None:
                with suppress(termios.error):
                    termios.tcsetattr(self._stream, termios.TCSANOW, self._original)
            self._stream.close()
            self._stream = None
            self._original = None

    def _read_response(self) -> bytes:
        deadline = time.monotonic() + self.timeout
        response = bytearray()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self._stream], [], [], remaining)[0]:
                message = bytes(response).strip()
                if message in (b"READY", b"OK", b"ERR"):
                    return message
                raise TimeoutError(
                    f"Истекло время ожидания ответа от {self.port} "
                    f"({self.timeout:g} с, {self.baudrate} бод). "
                    "Проверьте порт, скорость и готовность платы."
                )
            char = self._stream.read(1)
            if not char:
                raise ConnectionError(f"Устройство {self.port} отключено")
            if char == b"\n":
                return bytes(response).strip()
            response.extend(char)

    def send_frame(self, frame: str) -> None:
        if self._stream is None:
            raise DeviceError("Порт закрыт")

        data = memoryview(frame.encode("ascii"))
        deadline = time.monotonic() + self.timeout
        while data:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([], [self._stream], [], remaining)[1]:
                raise TimeoutError(f"Истекло время отправки кадра в {self.port}")
            written = self._stream.write(data)
            if not written:
                raise ConnectionError(f"Устройство {self.port} отключено")
            data = data[written:]
        self._stream.flush()

        response = self._read_response()
        if response == b"READY":
            response = self._read_response()
        if response == b"ERR":
            raise DeviceError("Устройство отклонило кадр (ERR)")
        if response != b"OK":
            raise DeviceError(f"Неизвестный ответ устройства: {response!r}")


def run_device(
    program: Program, port: str, device_leds: int = DEFAULT_DEVICE_LEDS, *,
    baudrate: int = DEFAULT_BAUDRATE, startup_wait: float = DEFAULT_STARTUP_WAIT,
) -> int:
    interpreter = Interpreter(program)
    _check_capacity(interpreter.led_count, device_leds)

    with SerialDevice(port, baudrate=baudrate, startup_wait=startup_wait) as device:
        def send_snapshot(snapshot: Snapshot) -> None:
            device.send_frame(encode_frame(snapshot, device_leds))

        def wait(delay_ms: int) -> None:
            time.sleep(delay_ms / 1000)

        return interpreter.run(send_snapshot, wait)
