import argparse
import sys
from pathlib import Path

from interpreter.device import DEFAULT_DEVICE_LEDS, run_device
from interpreter.errors import GlowError, SemanticErrors
from interpreter.parser import Parser
from interpreter.simulation import simulate


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Запуск программы Glow. Без порта работает симуляция.",
        allow_abbrev=False,
    )
    parser.add_argument("file", type=Path, metavar="FILE", help="файл .glow в UTF-8")
    parser.add_argument(
        "--port", metavar="PORT",
        help="порт устройства, например /dev/ttyUSB0",
    )
    parser.add_argument(
        "--device-leds", type=int, metavar="N",
        help=f"число светодиодов устройства (с --port, по умолчанию {DEFAULT_DEVICE_LEDS})",
    )
    args = parser.parse_args(argv)
    if args.device_leds is None:
        args.device_leds = DEFAULT_DEVICE_LEDS
    elif args.port is None:
        parser.error("--device-leds требует указания --port")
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
            run_device(program, args.port, args.device_leds)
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
