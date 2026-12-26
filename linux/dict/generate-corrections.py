"""Build the Word content script's synchronous, offline completion table."""
import json
from pathlib import Path
import struct
import sys

data = Path(__file__).resolve().parents[1] / "data/upstream"
records = (data / "english-corrections.dat").read_bytes()
hashes = {h for h, in struct.iter_unpack("<Q", (data / "contractions.hash").read_bytes())}
spelling = {}
contractions = {}
ambiguous = {"well", "were", "ill", "hell", "shell", "its", "wed", "shed"}
for h, offset, size in struct.iter_unpack("<QQI", (data / "english-corrections.idx").read_bytes()):
    word, replacement = records[offset:offset+size].decode().split("\0")
    if word not in ambiguous:
        (contractions if h in hashes else spelling)[word] = replacement
contractions.update({"lets": "let’s", "id": "I’d", "wont": "won’t"})
tables = json.dumps([spelling, contractions], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
Path(sys.argv[1]).write_text("// Generated from the KeyJaya 1.9.11 English tables.\nconst keyJayaCompletions = "+tables+";\n")
