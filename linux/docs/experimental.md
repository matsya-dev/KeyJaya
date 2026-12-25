# Scripture reference guide

KeyJaya 0.6.0 includes the scripture features below. To run the other Qt development tests with the KeyJaya input module too, use the experimental profile.

```sh
cmake -S . -B build-experimental -G Ninja -DKEYJAYA_EXPERIMENTAL=ON
cmake --build build-experimental
ctest --test-dir build-experimental --output-on-failure
```

## Scripture references

Type a reference and tap **Left Ctrl**. You can also place the caret inside an existing reference or select it in full. Press **Backspace** immediately after expansion to restore the exact reference you entered, including its capitalization and dash.

| Reference | Text inserted |
| --- | --- |
| `BG1.1` or `BG1.1V` | Bhagavad-gītā 1.1 in transliteration |
| `BG1.1T` | Its English translation |
| `BG1.1VT` | The verse followed by its translation |
| `BG1.1VTR` | The verse and translation, followed by `Bhagavad-gītā 1.1` |
| `BG1.1-3` | Verses 1 through 3 in order |
| `BG1.1-3T` | Translations of verses 1 through 3 |
| `BG1.1-3VT` | Each verse followed by its translation. Verses that share one translation are grouped together. |
| `BG1.1-3VTR` | The same verses and translations, followed by one citation, `Bhagavad-gītā 1.1-3` |

Add `R` at the end to place the citation on its own line after a blank line. It works with the default verse (`BG1.1R`), an explicit verse (`VR`), a translation (`TR`), or both (`VTR`). One immediate **Backspace** restores the original reference, including the suffix.

References are case-insensitive and use the seven books in the bundled KeyJaya pack (`BG`, `SB`, `CC`, `CB`, `ISO`, `BS`, and `NOI`). A range can cover up to 200 consecutive verses in the same chapter. You can repeat the chapter at the endpoint, as in `BG1.1-1.3`. A reversed range, a cross-chapter range, or any missing verse or translation requested by the reference leaves the text unchanged.

As in the original KeyJaya, the verse omits an opening speaker cue such as *dhṛtarāṣṭra uvāca*, and the translation keeps its attribution. A blank line separates verses and translations. These breaks use Unicode line separators (U+2028) so the editor can keep the expansion in one paragraph for undo.

For a 200-verse example, use `CC1.17.1-200R` for the verses and citation, or `CC1.17.1-200VTR` to include the translations. In Qt 6, long-range undo requires the KeyJaya input module (`QT_IM_MODULE=keyjaya`). The editor must be able to hold the entire passage. A standard Qt single-line field allows 32,767 UTF-16 units by default.
