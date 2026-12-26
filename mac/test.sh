#!/bin/bash
# Engine tests: KeyJaya's own italics/style suites (ControlItalicTests, BookStyleTests,
# NameExceptionTests from ../tests, unchanged) plus the Mac word/passage request tests.
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(cd .. && pwd)"
dotnet run --project tests/KeyJayaTests.csproj -c Release -p:KeyJayaSrc="$ROOT/shared/engine" -- "$ROOT"
