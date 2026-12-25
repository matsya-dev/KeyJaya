# KeyJaya encoding sources

The Word adapter uses [KeyJaya 1.9.11, commit c99ca410](https://github.com/matsya-dev/KeyJaya/tree/c99ca41077025a2e0ae4910f31bad27e9003ac3d). Its original MIT license is included in [the project notices](../data/notices/LICENSE).

* [Core.cs](https://github.com/matsya-dev/KeyJaya/blob/c99ca41077025a2e0ae4910f31bad27e9003ac3d/src/Core.cs) defines the Unicode and Balaram mapping. Both Unicode anusvāra forms share one Balaram code. Decoding that code selects the first form in the upstream mapping.
* [SingleLetters.cs](https://github.com/matsya-dev/KeyJaya/blob/c99ca41077025a2e0ae4910f31bad27e9003ac3d/src/SingleLetters.cs) supplies the case-sensitive letter cycles and built-in font families and styles. Duplicate legacy forms are skipped when cycling.
* [The factory font configuration](https://github.com/matsya-dev/KeyJaya/blob/c99ca41077025a2e0ae4910f31bad27e9003ac3d/defaults/font-encoding.tsv) is preserved in [encoding-fonts.tsv](encoding-fonts.tsv). Recognition requires an exact family and style after case and whitespace normalization. ScaGoudy is legacy. ScaGoudy Unicode uses Unicode. An unknown nonempty name uses Unicode. Word ranges with a missing font name, mixed fonts, or a known incompatible script font are left alone.
* [The factory triggers](../data/source/short-trigger-defaults.yml) contain separate Unicode and Balaram strings. The add-in preserves each exact factory replacement. For Linux additions in `data/source/linux-short-triggers.tsv`, it converts the supplied Unicode expansion to the selected encoding.

Run `python3 dict/generate-word-data.py --check` and `node word-addin/encoding.test.js` from the project root to verify the data and behavior offline.
