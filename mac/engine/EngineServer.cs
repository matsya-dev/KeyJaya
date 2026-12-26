// KeyJaya engine server for macOS.
// Runs KeyJaya's original C# conversion engine (Core.cs and friends, unchanged)
// and answers requests from the Mac menu bar app over stdin/stdout.
//
// Protocol: one request per line, fields separated by TAB.
//   tap<TAB>word[<TAB>mode] -> spellings to cycle through for a word-key tap
//                            (abbreviations and verse references first, like Windows)
//   letter<TAB>c[<TAB>mode] -> next diacritic form of a single letter (mode: unicode|balaram)
//   convert<TAB>mode<TAB>text -> convert a selection (mode: unicode, balaram, plain,
//                            devanagari, bengali, itrans)
//   word<TAB>input<TAB>mode<TAB>context<TAB>surface
//                         -> the word-key cycle with automatic italics, as a JSON object:
//                            {"choices":[{"text":..,"spans":[[start,length,italic,force],..]},..],
//                             "first":i, "origin":j, "expansion":bool}
//                            surface: rich (spans), markdown (*italic* markers in text) or plain.
//                            "origin" is the position that restores the exact original text and
//                            formatting; "first" is the position the first tap applies.
//   passage<TAB>mode<TAB>text<TAB>surface<TAB>prefix
//                         -> a selected passage: {"text":converted,"spans":[..]} under the
//                            BBT/BVT passage policy (loanwords roman, names by context, titles).
//   script<TAB>mode<TAB>text<TAB>surface<TAB>prefix
//                         -> the Windows output shortcuts (Ctrl+. , / \ [ ]): converts from any
//                            source encoding with ConvertSource; mode unicode, balaram, plain,
//                            itrans (Hindi Devanagari when the ITRANS key is set to Hindi),
//                            devanagari or bengali. Same {"text","spans"} as passage.
//   language[<TAB>sanskrit|hindi] -> what the ITRANS key produces (sets it when given)
//   correct<TAB>text      -> autocorrect/contraction for a word just finished with a space or
//                            punctuation (text ends with that character): [replacement] or []
//   corrections[<TAB>spelling<TAB>contractions] -> ["true"|"false", "true"|"false"] (sets when given)
//   font<TAB>name...      -> ["unicode"|"balaram"] from font-encoding.tsv; [] if a font to ignore
//   ping                  -> ["pong"]
// Every response is one line of JSON: an array of strings (empty = nothing to do) or an object.
// Italic/roman decisions all come from KeyJaya's own engine (ControlItalics.cs, Core.cs,
// SelectionFormatting.cs); this file only packages them. Offsets are UTF-16 code units.
using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Collections.Generic;
using KeyJaya;

static class EngineServer
{
    static readonly JsonSerializerOptions Json = new JsonSerializerOptions
    {
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping
    };

    static FontEncoding fonts = new FontEncoding(null);

    static int Main(string[] args)
    {
        if (args.Length < 1)
        {
            Console.Error.WriteLine("usage: keyjaya-engine <root folder with data/ assets/ config/>");
            return 2;
        }
        Console.InputEncoding = new UTF8Encoding(false);
        var stdout = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true };
        var stdin = new StreamReader(Console.OpenStandardInput(), new UTF8Encoding(false));

        Core core;
        try { core = new Core(args[0]); }
        catch (Exception e)
        {
            Console.Error.WriteLine("engine failed to load: " + e.Message);
            return 1;
        }
        fonts = new FontEncoding(args[0]);
        Console.Error.WriteLine("engine ready " + KeyJaya.Version.Current);

        string line;
        while ((line = stdin.ReadLine()) != null)
        {
            object result;
            try { result = Handle(core, line); }
            catch (Exception e)
            {
                Console.Error.WriteLine("request failed: " + e.Message);
                result = new string[0];
            }
            stdout.WriteLine(JsonSerializer.Serialize(result ?? new string[0], Json));
        }
        core.Dispose();
        return 0;
    }

    // Requests can carry newlines/tabs only inside JSON-escaped text, so unescape \n \t \\ here.
    static string Unescape(string s)
    {
        if (s.IndexOf('\\') < 0)
            return s;
        var b = new StringBuilder(s.Length);
        for (int i = 0; i < s.Length; i++)
        {
            char c = s[i];
            if (c == '\\' && i + 1 < s.Length)
            {
                char n = s[++i];
                b.Append(n == 'n' ? '\n' : n == 't' ? '\t' : n);
            }
            else
                b.Append(c);
        }
        return b.ToString();
    }

    public static object Handle(Core core, string line)
    {
        string[] f = line.Split('\t');
        switch (f[0])
        {
            case "ping":
                return new[] { "pong" };
            case "tap":
                return Tap(core, Unescape(f[1]), Mode(f, 2));
            case "letter":
            {
                string letterMode = Mode(f, 2);
                if (letterMode == "plain")
                    return new string[0];   // plain ASCII has no diacritic letter forms
                string next = SingleLetters.Next(f[1], letterMode);
                return next == null ? new string[0] : new[] { next };
            }
            case "word":
                return WordPlan(core, Unescape(f[1]), Mode(f, 2), f.Length > 3 ? Unescape(f[3]) : null, f.Length > 4 ? f[4] : "plain");
            case "passage":
                return Passage(core, f[1], Unescape(f[2]), f.Length > 3 ? f[3] : "plain", f.Length > 4 ? Unescape(f[4]) : "");
            case "script":
                return Script(core, f[1], Unescape(f[2]), f.Length > 3 ? f[3] : "plain", f.Length > 4 ? Unescape(f[4]) : "");
            case "language":
                if (f.Length > 1 && (f[1] == "sanskrit" || f[1] == "hindi"))
                    core.ScriptOptions.SetLanguage(f[1]);
                return new[] { core.ScriptOptions.Language };
            case "correct":
            {
                string corrected = f.Length > 1 ? core.CorrectCompletedWord(Unescape(f[1])) : null;
                return corrected == null ? new string[0] : new[] { corrected };
            }
            case "corrections":
                if (f.Length > 2)
                    core.AutomaticCorrections.Set(f[1] == "true", f[2] == "true");
                return new[] { core.AutomaticCorrections.Spelling ? "true" : "false", core.AutomaticCorrections.Contractions ? "true" : "false" };
            case "font":
            {
                // Any listed name (family, full name, PostScript name) that maps decides.
                string found = "unicode";
                for (int i = 1; i < f.Length; i++)
                {
                    if (string.IsNullOrWhiteSpace(f[i]))
                        continue;
                    string mode = fonts.Resolve(f[i]);
                    if (mode == null)
                        return new string[0];
                    if (mode == "balaram")
                        found = "balaram";
                }
                return new[] { found };
            }
            case "convert":
            {
                string text = Unescape(f[2]);
                string output = core.ConvertHighlighted(text, f[1]);
                return output == null || output == text ? new string[0] : new[] { output };
            }
            default:
                return new string[0];
        }
    }

    // Same order as the Windows caret command: configured abbreviation, then scripture
    // reference, then single number / word spellings (CaretChoices).
    public sealed class Choice
    {
        public string text { get; set; }
        public int[][] spans { get; set; }
    }

    public sealed class Plan
    {
        public Choice[] choices { get; set; }
        public int first { get; set; }
        public int origin { get; set; }
        public bool expansion { get; set; }
    }

    public sealed class PassageResult
    {
        public string text { get; set; }
        public int[][] spans { get; set; }
    }

    static readonly int[][] NoSpans = new int[0][];
    static readonly Plan NoPlan = new Plan { choices = new Choice[0], first = -1, origin = -1 };

    // Like KeyJaya's Word path, adjacent forced italic spans merge across spaces/punctuation.
    static int[][] Spans(string output, ItalicSpan[] spans)
    {
        spans = WordSelection.MergeVerseSpans(output, spans);
        return spans == null ? NoSpans : spans.Select(x => new[] { x.Start, x.Length, x.Italic ? 1 : 0, x.Force ? 1 : 0 }).ToArray();
    }

    // Mirrors KeyJaya's Windows caret-word command (Runtime.cs): abbreviations and verse
    // references expand with CtrlItalics; other words use PrepareControlWord when formatting
    // (a correctly spelled eligible word first gains italics, then cycles alternatives, then
    // returns to its original formatting) or PrepareWordConversion when not.
    public static Plan WordPlan(Core core, string input, string mode, string context, string surface)
    {
        if (string.IsNullOrEmpty(input))
            return NoPlan;
        bool format = (surface == "rich" || surface == "markdown") && Core.AutomaticItalicMode(mode);
        string prefix = context != null && context.EndsWith(input, StringComparison.Ordinal) ? context.Substring(0, context.Length - input.Length) : "";
        string[] choices;
        int origin, first;
        Func<string, ItalicSpan[]> policy;
        string expansion = core.CtrlExpansion(input, mode);
        if (expansion != null)
        {
            choices = new[] { expansion, input };
            origin = 1;
            first = 0;
            policy = value => core.CtrlItalics(input, value, mode);
        }
        else
        {
            var plan = format ? core.PrepareControlWord(input, mode, context) : core.PrepareWordConversion(input, mode, context);
            choices = plan.Choices;
            string text = plan.Text;
            bool contextual = plan.Contextual;
            origin = plan.OriginalFormattingIndex;
            if (choices.Length == 0)
            {
                choices = core.CaretChoices(EncodingMap.Ascii(input), mode);
                contextual = false;
                origin = -1;
                text = choices.Length == 0 ? null : Core.NextSpelling(input, choices);
            }

            if (choices.Length == 0)
                return NoPlan;
            string next = origin >= 0 && text == input ? choices[0] : Core.NextSpelling(input, choices, contextual);
            if (origin < 0)
            {
                // Make the last stop of the cycle the exact original, as the Windows cycle does
                // when the typed spelling is one of the choices.
                origin = Array.IndexOf(choices, input);
                if (origin < 0)
                {
                    choices = choices.Concat(new[] { input }).ToArray();
                    origin = choices.Length - 1;
                }
            }

            first = Math.Max(0, Array.IndexOf(choices, next));
            policy = value => core.ControlItalics(input, value, mode, true, context);
        }

        var items = new Choice[choices.Length];
        for (int i = 0; i < choices.Length; i++)
        {
            if (i == origin)
                items[i] = new Choice { text = input, spans = NoSpans };
            else if (!format)
                items[i] = new Choice { text = choices[i], spans = NoSpans };
            else if (surface == "markdown")
                items[i] = new Choice { text = MarkdownFormatting.Apply(choices[i], policy, prefix, ""), spans = NoSpans };
            else
                items[i] = new Choice { text = choices[i], spans = Spans(choices[i], policy(choices[i])) };
        }

        // Nothing to do when the first stop is the unchanged word with no formatting change.
        if (first == origin || items[first].text == input && items[first].spans.Length == 0)
            return NoPlan;
        return new Plan { choices = items, first = first, origin = origin, expansion = expansion != null };
    }

    // Selected passages use the BBT/BVT passage policy (individual = false): loanwords such as
    // guru and yoga stay roman, contextual names stay roman, eligible terms are italicized even
    // when their spelling is already correct.
    public static PassageResult Passage(Core core, string mode, string text, string surface, string prefix)
    {
        string output = core.ConvertHighlighted(text, mode) ?? text;
        bool format = (surface == "rich" || surface == "markdown") && Core.AutomaticItalicMode(mode);
        if (!format)
            return new PassageResult { text = output, spans = NoSpans };
        Func<string, ItalicSpan[]> policy = value => core.ControlItalics(null, value, mode, false);
        if (surface == "markdown")
            return new PassageResult { text = MarkdownFormatting.Apply(output, policy, prefix ?? "", ""), spans = NoSpans };
        return new PassageResult { text = output, spans = Spans(output, policy(output)) };
    }

    // The Windows output shortcuts: any source (Unicode, Balarama, ITRANS, scripts) to `mode`.
    // Italics follow the passage policy, and only for Roman output (never Devanagari/Bengali).
    public static PassageResult Script(Core core, string mode, string text, string surface, string prefix)
    {
        mode = core.ScriptOptions.ShortcutMode(mode);
        string output = core.ConvertSource(text, mode) ?? text;
        bool format = (surface == "rich" || surface == "markdown") && Core.AutomaticItalicMode(mode);
        if (!format)
            return new PassageResult { text = output, spans = NoSpans };
        Func<string, ItalicSpan[]> policy = value => core.ControlItalics(null, value, mode, false);
        if (surface == "markdown")
            return new PassageResult { text = MarkdownFormatting.Apply(output, policy, prefix ?? "", ""), spans = NoSpans };
        return new PassageResult { text = output, spans = Spans(output, policy(output)) };
    }

    // Letter/word encoding: "unicode" (IAST), "balaram" (legacy fonts) or "plain" (ASCII).
    static string Mode(string[] fields, int index)
    {
        if (fields.Length > index && (fields[index] == "balaram" || fields[index] == "plain"))
            return fields[index];
        return "unicode";
    }

    public static string[] Tap(Core core, string word, string mode)
    {
        if (string.IsNullOrEmpty(word))
            return new string[0];
        string expansion = core.CtrlExpansion(word, mode);
        if (expansion != null)
            return new[] { expansion };
        var choices = core.CaretChoices(EncodingMap.Ascii(word), mode);
        if (choices.Length == 0)
            choices = core.CaretChoices(word, mode);
        return choices;
    }
}
