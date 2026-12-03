import json
import sys
from pathlib import Path

# Running this file directly puts pascal/ on sys.path, so add its parent.
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pascal.errors import PascalError
from pascal.interpreter import execute
from pascal.parser import Parser


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python main.py path/to/program.pas", file=sys.stderr)
        return 1

    filename = args[0]
    try:
        source = Path(filename).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        print(f"{filename}: {error}", file=sys.stderr)
        return 1

    try:
        program = Parser(source).parse()
        variables = execute(program)
        output = json.dumps(variables, sort_keys=True, allow_nan=False)
    except PascalError as error:
        print(
            f"{filename}:{error.line}:{error.column}: {error.category}: {error}",
            file=sys.stderr,
        )
        return 1
    except (ValueError, OverflowError) as error:
        print(f"{filename}:1:1: runtime: {error}", file=sys.stderr)
        return 1

    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
