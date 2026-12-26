"""Check exact-key matching and bounds in small, deliberately altered stores."""
import pathlib
import struct
import subprocess
import sys
import tempfile


def hash_key(key):
    h = 14695981039346656037
    for b in key.encode():
        h = ((h ^ b) * 1099511628211) % (1 << 64)
    return h


with tempfile.TemporaryDirectory() as tmp:
    root = pathlib.Path(tmp)
    root.joinpath("common-aliases.tsv").write_text("# test\n")
    root.joinpath("english.hash").write_bytes(struct.pack("<Q", hash_key("and")))
    for filename in ("english-corrections.idx", "english-corrections.dat", "contractions.hash",
                     "bbt-roman-names.tsv", "book-compounds.tsv"):
        (root/filename).symlink_to(pathlib.Path(__file__).resolve().parents[1]/"data/upstream"/filename)
    key = "sampleterm"
    h = hash_key(key)
    wrong = b"wrong-key\x00other"
    right = (key + "\0śabda").encode()
    pair = struct.pack("<QQI", h, 0, len(wrong)) + struct.pack("<QQI", h, len(wrong), len(right))
    root.joinpath("conversion.idx").write_bytes(pair)
    root.joinpath("conversion.dat").write_bytes(wrong + right)
    for stem in ("cycle", "sanskrit-morphology"):
        root.joinpath(stem + ".dat").write_bytes(wrong)
        root.joinpath(stem + ".idx").write_bytes(struct.pack("<QQI", h, 0, len(wrong)))

    def probe():
        return subprocess.run([sys.argv[1], tmp, key], capture_output=True, text=True)

    result = probe()
    if result.returncode or result.stdout != "śabda\n":
        sys.exit(f"Exact-key collision check failed: {result}")
    root.joinpath("conversion.idx").write_bytes(struct.pack("<QQI", h, 2**64 - 1, len(right)))
    result = probe()
    if result.returncode != 1 or result.stdout or "record bounds" not in result.stderr:
        sys.exit(f"Invalid record bounds check failed: {result}")
