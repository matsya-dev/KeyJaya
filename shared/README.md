# Shared KeyJaya components

`engine/` contains the original C# conversion sources compiled by the Windows and macOS implementations. Keep the supported C# language/runtime compatibility and share conversion policy here instead of duplicating it in native adapters.

The shared runtime dictionaries, rules, and defaults remain in the repository's `data/`, `assets/`, and `defaults/` directories. Their established paths, hashes, and installed resource layout are unchanged. Linux currently has its own implementation and packaged data under `linux/`.

See [repository layout](../CONTRIBUTING.md#repository-layout) and [the code map](../docs/ARCHITECTURE.md).
