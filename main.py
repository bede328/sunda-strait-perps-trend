"""Sandbox entrypoint: copy the bind receipt to the output folder.

The make.fun sandbox runs offline with no secrets; the live bot (bot.py)
runs on the entrant's own machine. Paths can be overridden for local tests.
"""
import os
import shutil
from pathlib import Path


def main() -> None:
    src = Path(os.environ.get("PREDICTED_IN", "/bot/PREDICTED.json"))
    dst = Path(os.environ.get("PREDICTED_OUT", "/output/PREDICTED.json"))
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


if __name__ == "__main__":
    main()
