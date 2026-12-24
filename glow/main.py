import argparse
import math
import sys
from pathlib import Path

from interpreter import device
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
    mode.add_argument("--device", "--port", dest="port", help="порт Arduino, например /dev/ttyACM0")
    parser.add_argument("--baud", type=int, choices=device.BAUD_RATES, help="скорость порта")
    parser.add_argument("--startup-wait", type=float, help="ожидание запуска платы в секундах")
    parser.add_argument("--device-leds", type=int, help="число светодиодов устройства")
    args = parser.parse_args(argv)

    if args.port is None and any(x is not None for x in (args.baud, args.startup_wait, args.device_leds)):
        parser.error("Для настроек платы укажите --device или --port")
    args.baud = args.baud or device.DEFAULT_BAUDRATE
    if args.startup_wait is None:
        args.startup_wait = device.DEFAULT_STARTUP_WAIT
    if args.device_leds is None:
        args.device_leds = device.DEFAULT_DEVICE_LEDS
    if not 0 <= args.startup_wait < math.inf:
        parser.error("--startup-wait должен быть неотрицательным числом")
    if args.device_leds <= 0:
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
            device.run_device(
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
