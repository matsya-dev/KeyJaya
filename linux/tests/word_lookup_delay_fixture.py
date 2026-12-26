"""One local native-messaging reply for the disposable Chromium settings tests."""
import json
from pathlib import Path
import struct
import sys
import time

# word_direct_modes.mjs copies this file next to these one-time test gates.
here = Path(__file__).resolve().parent
if not here.name.startswith("keyjaya-word-modes-"):
    raise SystemExit("Only run from the private Chromium fixture directory")
length, = struct.unpack("=I", sys.stdin.buffer.read(4))
if not 0 < length <= 1024:
    raise SystemExit("Unexpected message size")
request = json.loads(sys.stdin.buffer.read(length))
if request == {"watchTriggers": True}:
    snapshot = json.dumps({"triggers": [["SG7", "Śrī Guru"]]}).encode()
    sys.stdout.buffer.write(struct.pack("=I", len(snapshot)) + snapshot)
    sys.stdout.buffer.flush()
    sys.stdin.buffer.read(1)
    raise SystemExit(0)
forms = {"raja": ["rāja", "rājā"], "rama": ["rāma", "ramā"],
         "mandala": ["maṇḍala"], "gita": ["gītā"], "guru": [], "Krishna": ["Kṛṣṇa"]}
if set(request) != {"token"} or request["token"] not in forms:
    raise SystemExit("Expected exactly one fixture word")
word = request["token"]
(here / ("asked-" + word)).touch()
for _ in range(400):
    if (here / ("allow-" + word)).exists():
        break
    time.sleep(.01)
else:
    raise SystemExit("Test did not release the lookup")
answer = json.dumps({"candidates": forms[word], "italic": word in ("guru","raja"), "current": word=="guru"}).encode("utf-8")
sys.stdout.buffer.write(struct.pack("=I", len(answer)) + answer)
sys.stdout.buffer.flush()
(here / ("replied-" + word)).touch()
