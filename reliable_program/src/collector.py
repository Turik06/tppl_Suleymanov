import csv
import os
import sys
import time
from pathlib import Path
from queue import Queue
from threading import Event, Thread

from .client import Requester
from .protocol import Sensor


class Collector:
    def __init__(self, sensor: Sensor):
        self.sensor = sensor
        self.path = Path(sensor.filename)
        self.q = Queue(maxsize=256)
        self.stop = Event()
        self.requests = []
        self.saved = 0
        self.failed = False

    def write_csv(self):
        seen = set()
        finished = False
        try:
            if self.path.is_file():
                self.path.rename(f"{self.path}.{time.time_ns()}.bak")
            with self.path.open("x", newline="", encoding="utf-8") as file:
                writer = csv.writer(file)
                writer.writerow(self.sensor.header)
                file.flush()

                for data in iter(self.q.get, None):
                    key = self.sensor.key(data)
                    if key in seen:
                        continue
                    writer.writerow(data)
                    file.flush()
                    seen.add(key)
                    self.saved += 1
                finished = True
                os.fsync(file.fileno())
        except (OSError, csv.Error) as error:
            self.failed = True
            self.stop.set()
            print(f"Ошибка записи {self.path}: {error}", file=sys.stderr)
            # Освобождаем очередь, чтобы потоки могли завершиться.
            if not finished:
                while self.q.get() is not None:
                    pass

    def summary(self):
        received = sum(r.received for r in self.requests)
        valid = sum(r.valid for r in self.requests)
        return f"{self.sensor.name}: received={received}, valid={valid}, saved={self.saved}"


def collect(collectors, args, progress=None):
    started = time.monotonic()
    deadline = started + args.duration
    readers = []
    writers = []
    try:
        for collector in collectors:
            sensor = collector.sensor
            writer = Thread(target=collector.write_csv, name=f"{sensor.name}-csv")
            writer.start()
            writers.append(writer)

            for number in range(1, args.connections + 1):
                requester = Requester(args.host, sensor, collector.q)
                collector.requests.append(requester)
                thread = Thread(
                    target=requester,
                    name=f"{sensor.name}-{number}",
                    args=(deadline, collector.stop, args.timeout, args.verbose),
                )
                thread.start()
                readers.append(thread)

        for thread in readers:
            while thread.is_alive():
                thread.join(timeout=1 if progress else None)
                if progress and thread.is_alive():
                    progress(time.monotonic() - started, collectors)
    finally:
        for collector in collectors:
            collector.stop.set()
        for thread in readers:
            if thread.is_alive():
                thread.join()
        for collector in collectors:
            collector.q.put(None)  # Конец очереди.
        for writer in writers:
            writer.join()

    if progress:
        progress(time.monotonic() - started, collectors)
