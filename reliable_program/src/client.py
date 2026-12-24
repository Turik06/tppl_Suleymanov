import socket
import sys
import time
from threading import current_thread

from .protocol import Sensor

HOSTS = ("84.237.21.36", "95.163.237.76")
MAX_BAD_PACKETS = 3


def exchange(sock, command, size, deadline, timeout, stop):
    # Читаем ответ по частям с общим тайм-аутом.
    now = time.monotonic()
    end = min(deadline, now + timeout)
    if stop.is_set() or end <= now:
        raise TimeoutError
    sock.settimeout(end - now)
    sock.sendall(command)

    data = bytearray()
    while len(data) < size:
        left = end - time.monotonic()
        if left <= 0 or stop.is_set():
            raise TimeoutError(f"получено {len(data)}/{size} байт")
        sock.settimeout(min(left, 0.1))
        try:
            # Читаем и лишние байты, чтобы заметить слишком длинный пакет.
            part = sock.recv(4096)
        except TimeoutError:
            continue
        if not part:
            raise ConnectionError(f"обрыв после {len(data)}/{size} байт")
        data.extend(part)
    return data


class Requester:
    def __init__(self, host, sensor: Sensor, q):
        self.hosts = (str(host),) if host else HOSTS
        self.sensor = sensor
        self.q = q
        self.received = 0
        self.valid = 0

    def read_packets(self, sock, deadline, stop, timeout, log):
        size = self.sensor.packet_size
        bad_packets = 0
        while not stop.is_set() and time.monotonic() < deadline:
            packet = exchange(sock, b"get", size, deadline, timeout, stop)
            self.received += 1
            data = self.sensor.parse(packet)
            if data is None:
                if len(packet) != size:
                    log(f"GET длина ответа {len(packet)} байт вместо {size}")
                else:
                    log("GET неверная контрольная сумма")
                bad_packets += 1
                if bad_packets >= MAX_BAD_PACKETS:
                    raise ConnectionError("несколько повреждённых ответов подряд")
                continue

            bad_packets = 0
            self.valid += 1
            self.q.put(data)

    def __call__(self, deadline, stop, timeout, verbose):
        host_index = 0
        failures = 0
        started = time.monotonic()

        def log(message):
            if verbose:
                elapsed = time.monotonic() - started
                source = f"{current_thread().name} {host}:{self.sensor.port}"
                print(f"[{elapsed:.3f}s] [{source}] {message}", file=sys.stderr)

        while not stop.is_set():
            wait = min(timeout, deadline - time.monotonic())
            if wait <= 0:
                return
            host = self.hosts[host_index]
            before = self.received
            stage = "CONNECT"
            try:
                with socket.create_connection((host, self.sensor.port), timeout=wait) as sock:
                    stage = "AUTH"
                    if exchange(sock, b"isu_pt", 7, deadline, timeout, stop) != b"granted":
                        raise ConnectionError("доступ отклонён")
                    log("AUTH доступ разрешён")

                    stage = "GET"
                    self.read_packets(sock, deadline, stop, timeout, log)
            except OSError as error:
                if stop.is_set() or time.monotonic() >= deadline:
                    return
                log(f"{stage} {type(error).__name__}: {error}")
                # Сначала пробуем тот же адрес, если он отвечал.
                if self.received > before:
                    failures = 0
                    continue
                host_index = (host_index + 1) % len(self.hosts)
                failures += 1
                if failures >= len(self.hosts):
                    stop.wait(min(0.1 * failures, 1, deadline - time.monotonic()))
