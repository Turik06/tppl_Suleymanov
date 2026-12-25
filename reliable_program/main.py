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
from statistics import quantiles
from tempfile import NamedTemporaryFile
from threading import Thread

HOSTS = ("95.163.237.76", "84.237.21.36")
CONNECT_TIMEOUT = 3
TIMEOUT = 1
CONNECTIONS = 4
IQR_FACTOR = 1.5
TARGET_PERCENT = 60
SENSORS = [
    (5123, ">Qfh", "temp_pressure.csv", "timestamp_us,temperature,pressure"),
    (5124, ">Qiii", "accel.csv", "timestamp_us,x,y,z"),
]


def timeout(deadline, limit=TIMEOUT):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return min(left, limit)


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
                with socket.create_connection(
                    (host, port), timeout(deadline, CONNECT_TIMEOUT)
                ) as sock:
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


def find_outliers(rows, columns):
    outliers = set()
    if len(rows) < 4:
        return outliers
    for index in range(len(columns)):
        q1, _, q3 = quantiles((row[index] for row in rows), method="inclusive")
        margin = IQR_FACTOR * (q3 - q1)
        for row in rows:
            if not q1 - margin <= row[index] <= q3 + margin:
                outliers.add(row)
    return outliers


def remove_outliers(path, columns, rows):
    outliers = find_outliers(rows, columns)
    if not outliers:
        return 0

    # Заменяем CSV только после того, как полностью записали очищенную версию.
    temp_path = None
    try:
        with NamedTemporaryFile(
            mode="w", newline="", dir=path.parent, suffix=".tmp", delete=False
        ) as file:
            temp_path = Path(file.name)
            writer = csv.writer(file)
            writer.writerow(columns)
            writer.writerows(row for row in rows if row not in outliers)
        temp_path.replace(path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return len(outliers)


def collect(port, fmt, filename, header, deadline):
    size = struct.calcsize(fmt) + 1
    queue = Queue(maxsize=256)
    seen = {}  # Индекс дублей с сохранением порядка строк для очистки CSV.
    columns = header.split(",")
    received = valid = active = 0
    failed = False

    try:
        path = Path(filename)
        if path.is_file():
            path.rename(f"{filename}.{time.time_ns()}.bak")
        with path.open("x", newline="", buffering=1) as file:
            writer = csv.writer(file)
            writer.writerow(columns)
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
                if not all(map(math.isfinite, row[1:])):
                    continue
                # У первого датчика измеряется абсолютное давление.
                if fmt == ">Qfh" and row[2] <= 0:
                    continue
                if row not in seen:
                    writer.writerow(row)
                    seen[row] = None
    except OSError as error:
        print(f"{filename}: {error}", file=sys.stderr)
        failed = True
        while active:
            if queue.get() is None:
                active -= 1

    saved = len(seen)
    if not failed:
        try:
            removed = remove_outliers(path, columns, seen)
        except OSError as error:
            print(f"{filename}: ошибка очистки CSV: {error}", file=sys.stderr)
            failed = True
        else:
            saved -= removed
            if removed:
                print(
                    f"{filename}: удалено строк с выбросами: {removed}", file=sys.stderr
                )

    if received and valid * 100 < TARGET_PERCENT * received:
        print(
            f"{filename}: valid/received = {valid / received:.1%}, ниже {TARGET_PERCENT}%",
            file=sys.stderr,
        )
    return f"received={received}, valid={valid}, saved={saved}", failed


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
