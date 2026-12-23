"""Alpha/config/system.yaml: the rules the bot trades."""

import yaml

from alpha import settings as cfg

FILE = cfg.HOME / "config" / "system.yaml"


def load() -> dict:
    return (yaml.safe_load(FILE.read_text(encoding="utf-8")) or {}) if FILE.exists() else {}


def update(**parts):
    """Replace the named top-level parts and leave the rest alone."""
    text = yaml.safe_dump({**load(), **parts}, sort_keys=False)
    FILE.write_text(text, encoding="utf-8", newline="\n")
