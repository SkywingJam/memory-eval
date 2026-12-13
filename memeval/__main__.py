import sys

from . import build as b


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "build":
        b.build()
    elif cmd == "check":
        from .checks import run
        return run("--no-selftest" in sys.argv, "--partial" in sys.argv)
    elif cmd == "score":
        from .score import main as m
        return m(sys.argv[2:])
    elif cmd == "split":
        b.make_split()
    elif cmd == "sheet":
        b.sheet()
    elif cmd == "mine":
        b.mine()
    elif cmd == "review":
        b.review(draw=int(sys.argv[2]) if len(sys.argv) > 2 else 1)
    elif cmd == "card":
        from .card import main as m
        return m()
    else:
        print("python3 -m memeval build|check|score|split|sheet|mine|card")
        return 2


sys.exit(main())
