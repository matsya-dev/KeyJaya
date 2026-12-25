"""Collect the factory and Linux short triggers and generate the Unicode table and guide.

The factory file at this revision uses JSON-quoted scalars for all of its
triggers and replacements. Reject other syntax so a future upstream format
change cannot silently drop or mistranslate entries.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

root = Path(__file__).resolve().parent
source = root.parent / "data/source/short-trigger-defaults.yml"
additions = source.with_name("linux-short-triggers.tsv")
destination = root / "abbreviations.inc"
source_sha256 = "47c1e9dd55dc9f8818b2d0d0b07f82b278585b0ea49d249df1080869f3cdf448"
ctrl_name = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")


def trigger_rows():
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != source_sha256:
        raise ValueError("Factory YAML differs from pinned KeyJaya 1.9.11")
    # The original also includes direct triggers, Balarama and plain output.
    entries = {}
    current = None
    for line in raw.decode("utf-8").splitlines():
        if not line.strip() or line.startswith("#") or line == "matches:":
            continue
        if line.startswith("  - trigger: "):
            current = json.loads(line.removeprefix("  - trigger: "))
            if current in entries:
                raise ValueError(f"Duplicate trigger: {current}")
            entries[current] = None
        elif line.startswith("    replace: ") and current and entries[current] is None:
            entries[current] = json.loads(line.removeprefix("    replace: "))
        elif line == "    keep_exact: true":
            continue  # All Unicode replacement strings below are kept verbatim.
        else:
            raise ValueError(f"Unrecognized factory entry: {line!r}")
    if any(not isinstance(v, str) or not v for v in entries.values()):
        raise ValueError("Missing replacement in factory YAML")

    # Core.CtrlShortExact uses the encoding-specific value before the bare key.
    # At this revision every eligible name has an explicit Unicode (>) value.
    names = {k for k in entries if ctrl_name.fullmatch(k)}
    names.update(k[:-1] for k in entries if k.endswith(">") and ctrl_name.fullmatch(k[:-1]))
    rows = {}
    for name in names:
        value = entries[name + ">"]
        if "{{" in value or "\0" in value:
            raise ValueError(f"Expected static Unicode replacement for {name}")
        rows[name] = (value, entries[name + "<"])

    # Linux additions use the regular encoding maps in Fcitx and Word.
    for line in additions.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        name, value = line.split("\t")
        if name in rows or not ctrl_name.fullmatch(name):
            raise ValueError(f"Duplicate or invalid Linux trigger: {name!r}")
        if not value or value != value.strip() or "\0" in value:
            raise ValueError(f"Invalid expansion for {name}")
        rows[name] = (value,)
    return dict(sorted(rows.items()))


def generate(rows):
    rows = ["    {" + json.dumps(name) + ", " + json.dumps(value, ensure_ascii=False) + "},"
            for name, value in rows]
    return ("// Generated from the factory and Linux short triggers by generate-abbreviations.py.\n"
            + "\n".join(rows) + "\n").encode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify the checked-in table")
    check = parser.parse_args().check
    rows = [(name, values[0]) for name, values in trigger_rows().items()]
    guide = ["# KeyJaya short triggers", "",
             "Type a trigger exactly as shown, release the letter keys, then tap **Left Ctrl**. "
             "For example, `K` becomes **Kṛṣṇa**. An immediate **Backspace** restores the trigger.",
             "", "| Type | Expansion |", "| --- | --- |"]
    for name, value in rows:
        escaped = value.replace("|", r"\|")
        guide.append(f"| `{name}` | {escaped} |")
    for path, rendered in ((destination, generate(rows)),
                           (root / "SHORT-TRIGGERS.md", ("\n".join(guide) + "\n").encode())):
        if check:
            if path.read_bytes() != rendered:
                raise SystemExit(f"{path.name} is stale. Run dict/generate-abbreviations.py.")
        else:
            path.write_bytes(rendered)
