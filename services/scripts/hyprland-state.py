#!/usr/bin/env python3
"""Read a complete bar snapshot; hyprctl --batch emits consecutive JSON values."""

import json
import subprocess
import sys


def parse_snapshot(text):
    decoder = json.JSONDecoder()
    snapshot = {}
    for key in ("monitors", "workspaces", "clients"):
        text = text.lstrip()
        value, end = decoder.raw_decode(text)
        if not isinstance(value, list):
            raise ValueError(f"Expected an array for {key}")
        snapshot[key] = value
        text = text[end:]
    if text.strip():
        raise ValueError("Unexpected data after the client snapshot")
    return snapshot


if __name__ == "__main__":
    try:
        result = subprocess.run(
            ["hyprctl", "-j", "--batch", "monitors;workspaces;clients"],
            capture_output=True, text=True, check=True, timeout=5,
        )
        print(json.dumps(parse_snapshot(result.stdout)))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Hyprland snapshot failed: {error}", file=sys.stderr)
        sys.exit(1)
