"""Ponto de entrada: python -m jobfinder <subcomando>."""
import sys

from jobfinder.cli.main import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
