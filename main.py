"""Sandbox entrypoint for Kirana Calm Forex: copy the bind receipt out.

The sandbox runs offline with no secrets; it only copies PREDICTED.json
from the repository root (/bot) to /output/PREDICTED.json, byte for
byte. The live forex bot is bot.py, run on the entrant's own machine.
"""
import os
import shutil
import sys


def main():
    bot_dir = os.environ.get("MAKEFUN_BOT_DIR", "/bot")
    output_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(output_dir, exist_ok=True)
    try:
        shutil.copyfile(os.path.join(bot_dir, "PREDICTED.json"),
                        os.path.join(output_dir, "PREDICTED.json"))
    except OSError as err:
        print(f"PREDICTED.json could not be copied: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
