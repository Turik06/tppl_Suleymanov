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
STARTUP_QUIET = 0.2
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

    def __init__(
        self, port: str, timeout: float = 2.0, *,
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
        self._fd = None
        self._original = None

    def __enter__(self):
        try:
            self._fd = os.open(self.port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        except FileNotFoundError as error:
            raise DeviceError(f"Порт {self.port} не найден. Проверьте путь в --device") from error
        except PermissionError as error:
            raise DeviceError(f"Нет прав на чтение и запись порта {self.port}") from error
        try:
            self._configure()
            self._drain_startup()
            self._first_frame = True
        except BaseException:
            self.close()
            raise
        return self

    def _configure(self) -> None:
        try:
            self._original = termios.tcgetattr(self._fd)
            tty.setraw(self._fd, termios.TCSANOW)
            settings = termios.tcgetattr(self._fd)
            settings[2] &= ~(termios.CSIZE | termios.PARENB | termios.CSTOPB | termios.CRTSCTS)
            settings[2] |= termios.CLOCAL | termios.CREAD | termios.CS8
            settings[4] = settings[5] = BAUD_RATES[self.baudrate]
            termios.tcsetattr(self._fd, termios.TCSANOW, settings)
        except termios.error as error:
            raise DeviceError(f"Не удалось настроить порт {self.port}: {error}") from error

    def _drain_startup(self) -> None:
        deadline = time.monotonic() + self.startup_wait
        received = False
        while (remaining := deadline - time.monotonic()) > 0:
            if not select.select([self._fd], [], [], min(STARTUP_QUIET, remaining))[0]:
                if received:
                    break
                continue
            if not os.read(self._fd, 1024):
                raise ConnectionError(f"Устройство {self.port} отключено")
            received = True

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

    def _read_response(self) -> bytes:
        deadline = time.monotonic() + self.timeout
        response = bytearray()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self._fd], [], [], remaining)[0]:
                message = bytes(response).removesuffix(b"\r")
                if message in (b"READY", b"OK", b"ERR"):
                    return message
                raise TimeoutError(
                    f"Истекло время ожидания ответа от {self.port} "
                    f"({self.timeout:g} с, {self.baudrate} бод). "
                    "Проверьте --baud и прошивку. Если плата долго загружается, увеличьте --startup-wait"
                )
            char = os.read(self._fd, 1)
            if not char:
                raise ConnectionError(f"Устройство {self.port} отключено")
            if char == b"\n":
                return bytes(response).removesuffix(b"\r")
            response.extend(char)

    def _write_frame(self, frame: str) -> None:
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

    def send_frame(self, frame: str) -> None:
        if self._fd is None:
            raise DeviceError("Порт закрыт")

        self._write_frame(frame)
        first_frame = self._first_frame
        self._first_frame = False
        response = self._read_response()
        if response == b"READY":
            try:
                response = self._read_response()
            except TimeoutError:
                if not first_frame:
                    raise
                self._write_frame(frame)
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
