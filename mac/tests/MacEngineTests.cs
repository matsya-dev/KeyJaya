// KeyJaya for Mac: engine regression tests.
// Runs KeyJaya's own Windows suites (ControlItalicContracts via BookStyleTests, NameExceptionTests)
// unchanged, then checks the Mac app's "word" and "passage" requests built on them.
// Usage: dotnet KeyJayaTests.dll <upstream KeyJaya folder (with data/)>
using System;
using System.Linq;

namespace KeyJaya
{
    public static class MacEngineTests
    {
        static int passed, failed;

        static void Check(bool ok, string label)
        {
            if (ok)
                passed++;
            else
            {
                failed++;
                Console.WriteLine("FAIL " + label);
            }
        }

        // 1 = italic, -1 = explicit roman, 0 = left unchanged, at UTF-16 offset `at`.
        static int StyleAt(int[][] spans, int at)
        {
            var span = spans.FirstOrDefault(s => s[0] <= at && at < s[0] + s[1]);
            return span == null ? 0 : span[2] == 1 ? 1 : -1;
        }

        static string Styled(EngineServer.PassageResult r, int italic)
        {
            return string.Join("|", r.spans.Where(s => s[2] == italic).Select(s => r.text.Substring(s[0], s[1])));
        }

        public static int Main(string[] args)
        {
            if (args.Length < 1)
            {
                Console.WriteLine("usage: KeyJayaTests <upstream KeyJaya folder>");
                return 2;
            }

            string root = args[0];
            Console.WriteLine("== KeyJaya Windows suites (unchanged) ==");
            int upstream = BookStyleTests.Main(new[] { root }) | NameExceptionTests.Main(new[] { root });
            Console.WriteLine("== Mac word/passage requests ==");
            using (var core = new Core(root))
            {
                // Correctly spelled eligible words: first tap = same spelling in italics,
                // then alternatives, last stop = exact original with original formatting.
                foreach (string word in new[] { "bhakti", "nitya", "dvijas", "guru", "dharma", "yoga", "karma", "gurus", "karmas" })
                    foreach (string mode in new[] { "unicode", "balaram", "plain" })
                    {
                        var plan = EngineServer.WordPlan(core, word, mode, "the " + word, "rich");
                        Check(plan.choices.Length >= 2 && plan.first == 0 && plan.choices[0].text == word, "formatting-only first stop: " + word + " " + mode);
                        Check(StyleAt(plan.choices[0].spans, 0) == 1, "single term italic (loanwords too): " + word + " " + mode);
                        Check(plan.origin == plan.choices.Length - 1 && plan.choices[plan.origin].text == word && plan.choices[plan.origin].spans.Length == 0, "origin restores original: " + word + " " + mode);
                    }

                // Words that need diacritics also gain italics.
                var raja = EngineServer.WordPlan(core, "raja", "unicode", "the raja", "rich");
                Check(raja.choices[raja.first].text == "rājā" && StyleAt(raja.choices[raja.first].spans, 0) == 1, "raja -> italic rājā first");
                Check(raja.choices.Any(c => c.text == "rāja" && StyleAt(c.spans, 0) == 1), "raja cycle has italic rāja");
                Check(raja.choices[raja.origin].text == "raja", "raja cycle returns to raja");
                var acaryas = EngineServer.WordPlan(core, "acaryas", "unicode", "the acaryas", "rich");
                Check(acaryas.choices[acaryas.first].text == "ācāryas" && StyleAt(acaryas.choices[acaryas.first].spans, 0) == 1, "plural gains diacritics and italics");
                var compound = EngineServer.WordPlan(core, "bhakti-yoga", "unicode", "bhakti-yoga", "rich");
                Check(StyleAt(compound.choices[compound.first].spans, 0) == 1 && StyleAt(compound.choices[compound.first].spans, 10) == 1, "hyphenated compound italic");

                // Proper names: converted, explicitly roman.
                foreach (string name in new[] { "Krishna", "Krsna", "Rama", "Prabhupada" })
                {
                    var plan = EngineServer.WordPlan(core, name, "unicode", "and " + name, "rich");
                    Check(plan.choices.Length > 0 && StyleAt(plan.choices[plan.first].spans, 0) == -1, "name stays roman: " + name);
                }

                // Ordinary English and protected homographs: nothing to do.
                foreach (string english in new[] { "the", "and", "because", "computer" })
                    Check(EngineServer.WordPlan(core, english, "unicode", "x " + english, "rich").choices.Length == 0, "English untouched: " + english);

                // Abbreviations and scripture expand; verses are one italic run.
                var sp = EngineServer.WordPlan(core, "SP", "unicode", "SP", "rich");
                Check(sp.expansion && sp.choices[0].text == "Śrīla Prabhupāda" && sp.choices[0].spans.All(s => s[2] == 0), "SP expands, names not italic");
                Check(sp.choices[sp.origin].text == "SP", "expansion cycles back to abbreviation");
                var verse = EngineServer.WordPlan(core, "BG18.66", "unicode", "BG18.66", "rich");
                string v = verse.choices[0].text;
                Check(verse.expansion && v.StartsWith("sarva-dharmān") && verse.choices[0].spans.Length == 1 && verse.choices[0].spans[0][1] == v.Length && verse.choices[0].spans[0][2] == 1, "Sanskrit verse wholly italic");
                var translation = EngineServer.WordPlan(core, "BG18.66T", "unicode", "BG18.66T", "rich");
                Check(translation.choices[0].text.StartsWith("Abandon") && !translation.choices[0].spans.Any(s => s[2] == 1 && s[1] > 40), "translation uses passage rules, not whole-verse italics");

                // Encodings: Balarama spellings get the same policy.
                var balaram = EngineServer.WordPlan(core, "Krishna", "balaram", "and Krishna", "rich");
                Check(balaram.choices[balaram.first].text == "Kåñëa" && StyleAt(balaram.choices[balaram.first].spans, 0) == -1, "Balarama name converted and roman");
                var balaramTerm = EngineServer.WordPlan(core, "raja", "balaram", "the raja", "rich");
                Check(balaramTerm.choices[balaramTerm.first].text == "räjä" && StyleAt(balaramTerm.choices[balaramTerm.first].spans, 0) == 1, "Balarama term italic");

                // Script output never gets automatic italics.
                foreach (string script in new[] { "devanagari", "bengali", "itrans" })
                    Check(EngineServer.Passage(core, script, "bhakti", "rich", "").spans.Length == 0, "no italics for " + script);

                // Disabled italics / plain fields: spellings only, no formatting at all.
                var plainField = EngineServer.WordPlan(core, "bhakti", "unicode", "x bhakti", "plain");
                Check(plainField.choices.All(c => c.spans.Length == 0 && !c.text.Contains("*")), "plain surface has no formatting");
                Check(EngineServer.Passage(core, "unicode", "bhakti and dharma", "plain", "").spans.Length == 0, "plain passage has no spans");

                // Markdown: italic markers, protected literals untouched, never in plain fields.
                var md = EngineServer.WordPlan(core, "bhakti", "unicode", "x bhakti", "markdown");
                Check(md.choices[md.first].text == "*bhakti*" && md.choices[md.origin].text == "bhakti", "Markdown word italics");
                Check(EngineServer.Passage(core, "unicode", "*dharma* and bhakti", "markdown", "").text == "dharma and *bhakti*", "Markdown passage policy");
                Check(EngineServer.Passage(core, "unicode", "`bhakti` and [bhakti](https://example.test)", "markdown", "").text == "`bhakti` and [bhakti](https://example.test)", "Markdown code and links protected");

                // Passages: BBT/BVT policy.
                string passage = "The guru taught bhakti-yoga, guru-sevā and Bhagavad-gītā to the dvijas in Vṛndāvana on Gaura-pūrṇimā; Kṛṣṇa, Prabhupāda, dharma, yoga and karma.";
                var r = EngineServer.Passage(core, "unicode", passage, "rich", "");
                string italic = "|" + Styled(r, 1) + "|", roman = "|" + Styled(r, 0) + "|";
                foreach (string term in new[] { "bhakti-yoga", "guru-sevā", "Bhagavad-gītā", "dvijas" })
                    Check(italic.Contains("|" + term + "|"), "passage italic: " + term);
                foreach (string term in new[] { "guru", "dharma", "yoga", "karma", "Kṛṣṇa", "Prabhupāda", "Vṛndāvana", "Gaura-pūrṇimā" })
                    Check(roman.Contains("|" + term + "|") && !italic.Contains("|" + term + "|"), "passage roman: " + term);
                var unchanged = EngineServer.Passage(core, "unicode", "nitya bhakti", "rich", "");
                Check(unchanged.text == "nitya bhakti" && StyleAt(unchanged.spans, 0) == 1 && StyleAt(unchanged.spans, 6) == 1, "unchanged spellings still italicized");

                // Output shortcuts (Windows Ctrl+. , / \ [ ]): any source to the chosen script.
                Check(EngineServer.Script(core, "devanagari", "kṛṣṇa bhakti", "rich", "").text == "कृष्ण भक्ति", "script: Devanagari");
                Check(EngineServer.Script(core, "devanagari", "kṛṣṇa", "rich", "").spans.Length == 0, "script: Devanagari never italic");
                Check(EngineServer.Script(core, "bengali", "Krishna", "plain", "").text == "কৃষ্ণ", "script: Bengali from ASCII");
                Check(EngineServer.Script(core, "unicode", "Kåñëa", "plain", "").text == "Kṛṣṇa", "script: Balarama to Unicode");
                Check(EngineServer.Script(core, "balaram", "Kṛṣṇa", "plain", "").text == "Kåñëa", "script: Unicode to Balarama");
                Check(EngineServer.Script(core, "plain", "Kṛṣṇa", "plain", "").text == "Krsna", "script: plain Roman");
                var scriptRich = EngineServer.Script(core, "unicode", "Kåñëa bhakti", "rich", "");
                Check(scriptRich.text == "Kṛṣṇa bhakti" && StyleAt(scriptRich.spans, 0) == -1 && StyleAt(scriptRich.spans, 6) == 1, "script: Unicode output keeps passage italics");

                // Autocorrect and contractions on a finished word.
                Check(core.CorrectCompletedWord("teh ") == "the ", "autocorrect: teh");
                Check(core.CorrectCompletedWord("dont ") == "don’t ", "contraction: dont");
                Check(core.CorrectCompletedWord("hello ") == null, "autocorrect leaves correct words");
                Check(core.CorrectCompletedWord("bhakti ") == null, "autocorrect leaves Sanskrit words");

                // Font encodings for Encoding: Auto.
                var balaramFont = EngineServer.Handle(core, "font\tBalaram Bold") as string[];
                var unicodeFont = EngineServer.Handle(core, "font\tTimes New Roman") as string[];
                var ignoredFont = EngineServer.Handle(core, "font\tInbenr") as string[];
                Check(balaramFont != null && balaramFont.SequenceEqual(new[] { "balaram" }), "font: Balarama font");
                Check(unicodeFont != null && unicodeFont.SequenceEqual(new[] { "unicode" }), "font: other fonts are Unicode");
                Check(ignoredFont != null && ignoredFont.Length == 0, "font: legacy script fonts ignored");
            }

            Console.WriteLine("Mac requests PASS: " + passed + " FAIL: " + failed);
            return upstream != 0 || failed != 0 ? 1 : 0;
        }
    }
}
