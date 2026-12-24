import argparse
import csv
import math
import socket
import struct
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import cycle
from pathlib import Path
from queue import Queue
from threading import Thread


HOSTS = ("95.163.237.76", "84.237.21.36")
TIMEOUT = 2
CONNECTIONS = 4
SENSORS = [
    (5123, ">Qfh", "temp_pressure.csv", "timestamp_us,temperature,pressure"),
    (5124, ">Qiii", "accel.csv", "timestamp_us,x,y,z"),
]


def timeout(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return min(left, TIMEOUT)


def exchange(sock, command, size, deadline):
    deadline = min(deadline, time.monotonic() + TIMEOUT)
    sock.settimeout(timeout(deadline))
    sock.sendall(command)
    data = b""
    while len(data) < size:
        sock.settimeout(timeout(deadline))
        part = sock.recv(4096)
        if not part:
            raise ConnectionError
        data += part
    return data


def request(port, size, deadline, queue):
    hosts = cycle(HOSTS)
    host = next(hosts)
    try:
        while time.monotonic() < deadline:
            try:
                with socket.create_connection((host, port), timeout(deadline)) as sock:
                    if exchange(sock, b"isu_pt", 7, deadline) != b"granted":
                        raise ConnectionError
                    while time.monotonic() < deadline:
                        packet = exchange(sock, b"get", size, deadline)
                        if len(packet) != size or sum(packet[:-1]) % 256 != packet[-1]:
                            queue.put(b"")
                            break
                        queue.put(packet[:-1])
            except OSError:
                host = next(hosts)
                time.sleep(max(0, min(0.05, deadline - time.monotonic())))
    finally:
        queue.put(None)


def collect(port, fmt, filename, header, deadline):
    size = struct.calcsize(fmt) + 1
    queue = Queue(maxsize=256)
    seen = set()
    received = valid = active = 0
    failed = False

    try:
        path = Path(filename)
        if path.is_file():
            path.rename(f"{filename}.{time.time_ns()}.bak")
        with path.open("x", newline="", buffering=1) as file:
            writer = csv.writer(file)
            writer.writerow(header.split(","))
            for _ in range(CONNECTIONS):
                Thread(target=request, args=(port, size, deadline, queue)).start()
                active += 1

            while active:
                payload = queue.get()
                if payload is None:
                    active -= 1
                    continue
                received += 1
                if not payload:
                    continue
                valid += 1
                row = struct.unpack(fmt, payload)
                row = tuple("nan" if math.isnan(x) else x for x in row)
                if row not in seen:
                    writer.writerow(row)
                    seen.add(row)
    except OSError as error:
        print(f"{filename}: {error}", file=sys.stderr)
        failed = True
        while active:
            if queue.get() is None:
                active -= 1

    return f"received={received}, valid={valid}, saved={len(seen)}", failed


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=float, default=60)
    duration = parser.parse_args(argv).duration
    if not math.isfinite(duration) or duration <= 0:
        parser.error("--duration должен быть положительным конечным числом")

    deadline = time.monotonic() + duration
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(collect, *sensor, deadline) for sensor in SENSORS]
    results = [job.result() for job in jobs]
    for number, (summary, _) in enumerate(results, 1):
        print(f"server{number}: {summary}")
    return int(any(failed for _, failed in results))


if __name__ == "__main__":
    raise SystemExit(main())
