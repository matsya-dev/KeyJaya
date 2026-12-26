# KeyJaya word and scripture data

The files in `upstream/` are unchanged copies from [KeyJaya 1.9.11, commit c99ca410](https://github.com/matsya-dev/KeyJaya/tree/c99ca41077025a2e0ae4910f31bad27e9003ac3d/data). The Windows application's data manifest identifies the data version as 1.9.4. The 0.6.0 release uses the conversion, spelling-cycle, Sanskrit morphology, English-protection, common-alias, English correction and contraction tables, and the BBT roman-name and attested-compound lists. It also includes the indexed Unicode scripture and translation records for Fcitx and Word. The included book texts retain their original rights and attribution.

Each configure checks all 15 bundled files against the SHA-256 hashes in `upstream-manifest.json`, copied from that commit. A build and its tests can run offline. To reproduce these inputs, check out the linked revision, copy the identically named files from its `data/` directory, then run the normal build. Preserve their exact bytes.

The upstream [licensing record](https://github.com/matsya-dev/KeyJaya/blob/c99ca41077025a2e0ae4910f31bad27e9003ac3d/docs/LICENSING.md) distinguishes original MIT-licensed code from dictionary and book-derived material. Notices and the Sanskrit morphology license are preserved in `notices/`. The corresponding [readable morphology table](https://github.com/matsya-dev/KeyJaya/blob/c99ca41077025a2e0ae4910f31bad27e9003ac3d/data/sanskrit-morphology-source.tsv.gz), [original morphology sources](https://github.com/matsya-dev/KeyJaya/tree/c99ca41077025a2e0ae4910f31bad27e9003ac3d/third_party/sanskrit-heritage) and [English dictionary sources](https://github.com/matsya-dev/KeyJaya/tree/c99ca41077025a2e0ae4910f31bad27e9003ac3d/third_party/scowl) are available at the pinned revision.

## Abbreviation defaults

`source/short-trigger-defaults.yml` is the unchanged [factory trigger table at the same revision](https://github.com/matsya-dev/KeyJaya/blob/c99ca41077025a2e0ae4910f31bad27e9003ac3d/assets/short-trigger-defaults.yml). Its SHA-256 is `47c1e9dd55dc9f8818b2d0d0b07f82b278585b0ea49d249df1080869f3cdf448`. The generated Unicode table includes all 195 factory Ctrl expansions and the Linux additions in `source/linux-short-triggers.tsv`. It preserves each replacement verbatim and excludes the other output encodings and literal snippets such as `:date`.

From the project directory, run `python3 dict/generate-abbreviations.py` to rebuild the compiled table. The `keyjaya.abbreviation_data` test checks the source digest and regenerates the table in memory to verify that the checked-in output is current. Lookups need no YAML parser or network access at runtime.

The Word add-in and the Chromium extension also use the explicit factory Balaram outputs and the upstream font classifications. See the source record in `word-addin/encoding-source.md`.

## Bhagavad-gītā references

`source/scripture-references.json` contains the rendered Unicode text from the 700 pinned Bhagavad-gītā verse records and their 700 translations. The verse omits the opening speaker cue according to KeyJaya’s scripture reader. The translation retains its attribution. Run `python3 dict/generate-word-data.py` to regenerate the native and Word tables and the extract from the pinned scripture pack. The editors preserve the verse line break using U+2028.

## First spelling in a Ctrl cycle

For ordinary book words, KeyJaya uses the corpus-frequency winner stored in `conversion.dat` before recovered alternatives. The [upstream cycle implementation](https://github.com/matsya-dev/KeyJaya/blob/c99ca41077025a2e0ae4910f31bad27e9003ac3d/src/Core.cs#L1872) describes this ordering. The bundled curated vocabulary common-alias, English correction and contraction tables, and the BBT roman-name and attested-compound lists supply preferred spellings for their entries. Words known only to the morphology table use its supplied order, since it does not give usage counts. When the highest-ranked spelling already matches the input, a single-word Ctrl tap advances to the first different spelling.

The requested editorial preference for `raja` promotes **rāja** ahead of **rājā**. The pinned conversion record names **rājā**, and the morphology table verifies both forms. This preference changes the order without adding or removing a spelling. It applies to capitalized forms as well.

The light and dark tray icons share one vector outline adapted for small panel sizes. The lettering comes from the original [KeyJaya application icon](https://github.com/matsya-dev/KeyJaya/blob/c99ca41077025a2e0ae4910f31bad27e9003ac3d/assets/keyjaya.ico), copied unchanged to `tray/keyjaya.ico`.
