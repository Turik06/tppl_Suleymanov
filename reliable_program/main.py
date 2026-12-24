import argparse
import math
import signal
import sys
from ipaddress import ip_address
from threading import current_thread, main_thread

if __package__:
    from .src.collector import Collector, collect
    from .src.protocol import ACCEL, TEMP_PRESSURE
else:
    from src.collector import Collector, collect
    from src.protocol import ACCEL, TEMP_PRESSURE


def show_progress(elapsed, collectors):
    counts = "  ".join(f"{c.sensor.name}={c.saved}" for c in collectors)
    print(f"\r{elapsed:.1f} с  Сохранено  {counts}", end="", file=sys.stderr, flush=True)


def seconds(value):
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("Укажите положительное конечное число секунд")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description="Сбор показаний двух сетевых датчиков")
    parser.add_argument(
        "--duration", type=seconds, default=60, help="время сбора в секундах (по умолчанию 60)"
    )
    parser.add_argument("--host", type=ip_address, help="IP-адрес обоих датчиков")
    parser.add_argument(
        "--connections",
        type=int,
        choices=range(1, 5),
        default=4,
        help="соединений на датчик (по умолчанию 4)",
    )
    parser.add_argument(
        "--timeout", type=seconds, default=2, help="тайм-аут в секундах (по умолчанию 2)"
    )
    parser.add_argument("--verbose", action="store_true", help="диагностика соединений")
    args = parser.parse_args(argv)

    collectors = [Collector(TEMP_PRESSURE), Collector(ACCEL)]
    progress = show_progress if sys.stderr.isatty() and not args.verbose else None

    def interrupt(signum, frame):
        for collector in collectors:
            collector.stop.set()

    previous = None
    if current_thread() is main_thread():
        previous = signal.signal(signal.SIGINT, interrupt)
    try:
        collect(collectors, args, progress)
        if progress:
            print(file=sys.stderr)
    finally:
        if previous is not None:
            signal.signal(signal.SIGINT, previous)

    for collector in collectors:
        print(collector.summary())
    return int(any(collector.failed for collector in collectors))


if __name__ == "__main__":
    raise SystemExit(main())
