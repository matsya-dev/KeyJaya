# Qt 6 input module

The `platforminputcontext` sources come from [fcitx5-qt 5.1.17](https://github.com/fcitx/fcitx5-qt/tree/bb7dfb0c0bea189d1ebd2d4dab1a1dfbdaed347a). Upstream Qt 6 links to the shared implementation in `qt5/platforminputcontext`. This directory contains the resolved C++ and header files plus `common/fcitxflags.h`. The Fcitx Qt D-Bus library is linked from the distribution.

The KeyJaya build supplies its own CMake file and plugin metadata. The factory in `main.cpp` registers the name `keyjaya` only. The patched input context provides selection information for paragraph-end edits in Qt editors. It also supports verified Backspace undo for long scripture expansions in the same Qt editor. The standard `fcitx` and `fcitx5` plugins remain available. The build requires the private Qt GUI development headers matching the Qt libraries used by the client.

Upstream copyright belongs to CSSlayer (wengxt@gmail.com), 2011–2023. Individual source files retain their attribution and license identifiers. The platform sources are BSD-3-Clause except `font.cpp` and `font.h`, whose headers specify GPL-2.0-or-later. The full license texts accompany this file.
