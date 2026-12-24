import argparse
import math
import sys
from pathlib import Path

from interpreter.device import (
    BAUD_RATES,
    DEFAULT_BAUDRATE,
    DEFAULT_DEVICE_LEDS,
    DEFAULT_STARTUP_WAIT,
    run_device,
)
from interpreter.errors import GlowError, SemanticErrors
from interpreter.parser import Parser
from interpreter.simulation import simulate


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Запуск программы Glow. Без порта работает симуляция.",
        allow_abbrev=False,
    )
    parser.add_argument("file", type=Path, metavar="FILE", help="файл .glow в UTF-8")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--simulate", action="store_true", help="симуляция без платы")
    mode.add_argument(
        "--device", "--port", dest="port", metavar="PORT",
        help="порт устройства, например /dev/ttyACM0",
    )
    parser.add_argument(
        "--baud", type=int, choices=BAUD_RATES,
        help=f"скорость порта в бодах (по умолчанию {DEFAULT_BAUDRATE})",
    )
    parser.add_argument(
        "--startup-wait", type=float, metavar="SECONDS",
        help=f"ожидание загрузки платы в секундах (по умолчанию {DEFAULT_STARTUP_WAIT:g})",
    )
    parser.add_argument(
        "--device-leds", type=int, metavar="N",
        help=f"число светодиодов устройства (по умолчанию {DEFAULT_DEVICE_LEDS})",
    )
    args = parser.parse_args(argv)
    if args.port is None:
        for option in ("baud", "startup_wait", "device_leds"):
            if getattr(args, option) is not None:
                parser.error(f"--{option.replace('_', '-')} требует указания --device или --port")
    if args.baud is None:
        args.baud = DEFAULT_BAUDRATE
    if args.startup_wait is None:
        args.startup_wait = DEFAULT_STARTUP_WAIT
    elif not math.isfinite(args.startup_wait) or args.startup_wait < 0:
        parser.error("--startup-wait должен быть конечным неотрицательным числом")
    if args.device_leds is None:
        args.device_leds = DEFAULT_DEVICE_LEDS
    elif args.device_leds <= 0:
        parser.error("--device-leds должен быть положительным целым числом")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        source = args.file.read_text(encoding="utf-8")
    except OSError as error:
        print(f"Не удалось прочитать {args.file}: {error.strerror}", file=sys.stderr)
        return 1
    except UnicodeDecodeError:
        print(f"Не удалось прочитать {args.file}: ожидается текст в UTF-8", file=sys.stderr)
        return 1

    try:
        program = Parser(source).parse()
        if args.port is None:
            simulate(program, sys.stdout)
        else:
            run_device(
                program, args.port, args.device_leds,
                baudrate=args.baud, startup_wait=args.startup_wait,
            )
    except (GlowError, SemanticErrors) as error:
        errors = error.errors if isinstance(error, SemanticErrors) else [error]
        for problem in errors:
            print(f"{args.file}:{problem}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"{args.file}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
