# KeyJaya for Windows

[Download KeyJaya](https://github.com/matsya-dev/KeyJaya/releases/tag/v1.9.11) · [Installation and user guide](../docs/USER_GUIDE.md)

## Development

Windows-specific C# source is in `src/`. The conversion engine compiled by both Windows and macOS is in `../shared/engine/`.

From the repository root on Windows:

```powershell
./windows/build.ps1
./windows/test.ps1 -Full
```

See [build instructions](../docs/BUILDING.md), [testing](../docs/TESTING.md) and [the code map](../docs/ARCHITECTURE.md). Build output remains in the repository's `out/` directory.
