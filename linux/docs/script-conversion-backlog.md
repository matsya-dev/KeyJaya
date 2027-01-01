# Linux script conversion backlog

The Linux input method and Word extension currently support Roman Unicode, Legacy (Balaram), and No diacritics. The macOS regression reports below require additional source or destination modes. The examples are acceptance cases for those modes.

| Reports | Missing mode | Acceptance cases |
| --- | --- | --- |
| 17, 20 | Devanagari to Roman | गोस्वामी → gosvāmī, ब्रह्म → brahma, महत् → mahat. Respect the final virāma. |
| 18, 22 | Roman to Devanagari | Precise input renders yajña as यज्ञ and sañjaya as सञ्जय. Common-spelling input renders sri as श्री, rsi as ऋषि, and radhe as राधे. |
| 19 | Cycling between scripts | A round trip from राधा-कृष्ण restores both the hyphen and कृष्ण. The exact gesture and intermediate sequence still need confirmation. |
| 21 | Bengali to Roman | Use Sanskrit spellings for recognized names and terms, including vaiṣṇava for বৈষ্ণব and devī for দেবী. An unfamiliar Bengali word uses b for ব. |
| 23 | Explicit ITRANS to Roman Unicode | Ami Ara nA → āmi āra nā. Uppercase long-vowel markers belong to this explicit source mode. |

## Spelling data follow-up

Report 27 names Vasistha and gurukula. Both have Linux first-tap tests. The rest of the approximately 80 entries need the original list and expected first choices.
