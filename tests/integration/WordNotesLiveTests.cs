// Opt-in live native adapter checks. Owns a fresh Word process and one scratch
// document; no resident, keyboard hooks, clipboard access or installed settings.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Xml;

namespace KeyJaya
{
    public static partial class WordNotesLiveTests
    {
        static int checks;
        static string scratch, current;
        static readonly List<object> samples = new List<object>();
        static object Get(object value, string name)
        {
            return value.GetType().InvokeMember(name, BindingFlags.GetProperty, null, value, null);
        }

        static void Set(object value, string name, object setting)
        {
            value.GetType().InvokeMember(name, BindingFlags.SetProperty, null, value, new[] { setting });
        }

        static object Call(object value, string name, params object[] args)
        {
            return value.GetType().InvokeMember(name, BindingFlags.InvokeMethod, null, value, args);
        }

        static void Free(object value)
        {
            if (value != null && Marshal.IsComObject(value))
                Marshal.ReleaseComObject(value);
        }

        static void Check(bool value, string message)
        {
            if (!value)
                throw new InvalidOperationException(current + ": " + message);
            checks++;
        }

        static void Trace(string text)
        {
            File.AppendAllText(Path.Combine(scratch, "trace.txt"), current + " " + text + Environment.NewLine);
        }

        static object NoteRange(object note, int offset, int length)
        {
            var range = Get(note, "Range");
            int start = Convert.ToInt32(Get(range, "Start"));
            string raw = Convert.ToString(Get(range, "Text"));
            if (raw.StartsWith("\u0002", StringComparison.Ordinal))
                start++;
            Call(range, "SetRange", start + offset, start + offset + length);
            return range;
        }

        static void Font(object range, string name, float size, int bold, int italic, int color)
        {
            object font = Get(range, "Font");
            try
            {
                Set(font, "Name", name);
                Set(font, "Size", size);
                Set(font, "Bold", bold);
                Set(font, "Italic", italic);
                Set(font, "Color", color);
                Set(font, "Underline", 0);
            }
            finally
            {
                Free(font);
            }
        }

        static string[] Fonts(object note, int length)
        {
            var result = new List<string>();
            object scope = Get(note, "Range");
            try
            {
                var map = (WordSelection.VisibleMap)typeof(WordSelection).GetMethod("Visible", BindingFlags.Static | BindingFlags.NonPublic).Invoke(null, new[] { scope });
                Check(map != null && map.Value.Length >= length, "visible native font coordinates cover the note text");
                for (int n = 0; n < length; n++)
                {
                    object range = Get(scope, "Duplicate"), font = null;
                    try
                    {
                        Call(range, "SetRange", map.NativeOffset(n), map.NativeOffset(n + 1));
                        font = Get(range, "Font");
                        result.Add(string.Join("|", new[] { "Name", "Size", "Bold", "Italic", "Color", "Underline" }.Select(name => Convert.ToString(Get(font, name))).ToArray()));
                    }
                    finally
                    {
                        Free(font);
                        Free(range);
                    }
                }
            }
            finally
            {
                Free(scope);
            }

            return result.ToArray();
        }

        static int Revisions(object note)
        {
            object range = Get(note, "Range"), revisions = Get(range, "Revisions");
            try
            {
                return Convert.ToInt32(Get(revisions, "Count"));
            }
            finally
            {
                Free(revisions);
                Free(range);
            }
        }

        static string XmlText(XmlNode root, XmlNamespaceManager ns)
        {
            var text = new StringBuilder();
            foreach (XmlNode paragraph in root.SelectNodes(".//w:p", ns))
            {
                foreach (XmlNode item in paragraph.SelectNodes(".//w:t[not(ancestor::w:del)] | .//w:tab[not(ancestor::w:del)] | .//w:br[not(ancestor::w:del)]", ns))
                    text.Append(item.LocalName == "t" ? item.InnerText : item.LocalName == "tab" ? "\t" : "\n");
                text.Append('\n');
            }

            return text.ToString().TrimEnd('\n');
        }

        static string[] Oracle(object document)
        {
            var xml = new XmlDocument
            {
                XmlResolver = null
            };
            xml.LoadXml(Convert.ToString(Get(document, "WordOpenXML")));
            var ns = new XmlNamespaceManager(xml.NameTable);
            ns.AddNamespace("pkg", "http://schemas.microsoft.com/office/2006/xmlPackage");
            ns.AddNamespace("w", "http://schemas.openxmlformats.org/wordprocessingml/2006/main");
            var result = new List<string>();
            var body = xml.SelectSingleNode("//pkg:part[@pkg:name='/word/document.xml']/pkg:xmlData/w:document/w:body", ns);
            Check(body != null, "independent document XML has a body");
            result.Add(XmlText(body, ns));
            foreach (string kind in new[]
            {
                "footnote",
                "endnote"
            }

            )
            {
                var notes = xml.SelectNodes("//pkg:part[@pkg:name='/word/" + kind + "s.xml']/pkg:xmlData/w:" + kind + "s/w:" + kind + "[not(@w:type)]", ns);
                Check(notes.Count == 2, "independent XML retains two " + kind + "s");
                foreach (XmlNode note in notes)
                {
                    string text = XmlText(note, ns);
                    Check(text.StartsWith(" ", StringComparison.Ordinal), "Word's generated note-number spacer remains intact");
                    result.Add(text.Substring(1));
                }
            }

            return result.ToArray();
        }

        static void SaveReport(string status, uint pid, uint before, string error = null)
        {
            File.WriteAllText(Path.Combine(scratch, "results.json"), new JavaScriptSerializer().Serialize(new { status = status, checks = checks, word_pid = pid, clipboard_sequence_before = before, clipboard_sequence_after = Native.GetClipboardSequenceNumber(), current_case = current, error = error, samples = samples }), new UTF8Encoding(false));
        }

        static object AddNote(object document, string collection, int position, string text)
        {
            object notes = Get(document, collection), range = Call(document, "Range", position, position);
            try
            {
                return Call(notes, "Add", range, Type.Missing, text);
            }
            finally
            {
                Free(range);
                Free(notes);
            }
        }

        static void Pane(object window, int view, int story)
        {
            object mode = Get(window, "View"), panes = null, body = null, notes = null;
            try
            {
                Set(mode, "SplitSpecial", 0);
                Set(mode, "Type", view);
                Set(mode, "SplitSpecial", story == 2 ? 7 : 8);
                panes = Get(window, "Panes");
                Check(Convert.ToInt32(Get(panes, "Count")) == 2, "notes pane is visible");
                body = Call(panes, "Item", 1);
                object bodyView = Get(body, "View");
                try
                {
                    Check(Convert.ToInt32(Get(bodyView, "Type")) == view, "body retains requested Draft/Outline view");
                }
                finally
                {
                    Free(bodyView);
                }

                notes = Call(panes, "Item", 2);
                Call(notes, "Activate");
            }
            finally
            {
                Free(notes);
                Free(body);
                Free(panes);
                Free(mode);
            }
        }

        static void Seed(object app, object document, object note, string input, bool mixed)
        {
            Set(document, "TrackRevisions", false);
            object revisions = Get(document, "Revisions");
            try
            {
                Call(revisions, "AcceptAll");
            }
            finally
            {
                Free(revisions);
            }

            object range = Get(note, "Range");
            try
            {
                string raw = Convert.ToString(Get(range, "Text"));
                int a = Convert.ToInt32(Get(range, "Start")) + (raw.StartsWith("\u0002", StringComparison.Ordinal) ? 1 : 0);
                int b = Convert.ToInt32(Get(range, "End")) - (raw.EndsWith("\r", StringComparison.Ordinal) ? 1 : 0);
                Call(range, "SetRange", a, b);
                Set(range, "Text", "Before. " + input + " After.");
            }
            finally
            {
                Free(range);
            }

            range = NoteRange(note, 0, 15 + input.Length);
            try
            {
                Font(range, "Calibri", 12, 0, 0, 0);
            }
            finally
            {
                Free(range);
            }

            range = NoteRange(note, 0, 8);
            try
            {
                Font(range, "Calibri", 14, -1, 0, 255);
            }
            finally
            {
                Free(range);
            }

            range = NoteRange(note, 8 + input.Length, 7);
            try
            {
                Font(range, "Calibri", 10, 0, 0, 32768);
            }
            finally
            {
                Free(range);
            }

            if (mixed)
            {
                range = NoteRange(note, 9, 1);
                try
                {
                    Font(range, "Consolas", 15, -1, 0, 16711680);
                }
                finally
                {
                    Free(range);
                }
            }

            range = NoteRange(note, 14 + input.Length, 1);
            object record = Get(app, "UndoRecord");
            try
            {
                Set(range, "Text", "?");
                Call(document, "UndoClear");
                Call(record, "StartCustomRecord", "Earlier scratch edit");
                try
                {
                    Set(range, "Text", ".");
                }
                finally
                {
                    Call(record, "EndCustomRecord");
                }
            }
            finally
            {
                Free(record);
                Free(range);
            }
        }

        static void Execute(object app, object document, object window, object note, object neighbor, IntPtr owner, int view, int story, bool tracking, string kind)
        {
            current = (view == 1 ? "Draft" : "Outline") + "/" + (story == 2 ? "footnote" : "endnote") + "/tracking=" + tracking + "/" + kind;
            int firstCheck = checks;
            string input = kind == "letter" ? "a" : kind == "expansion" ? "bg" : kind == "paragraph" ? "Krsna and raja" : "Krsna";
            string output = kind == "letter" ? "ā" : kind == "expansion" ? "Bhagavad-gītā 1.1" : kind == "paragraph" ? "Kṛṣṇa and rāja" : kind == "balarama" ? EncodingMap.Balaram("Kṛṣṇa") : "Kṛṣṇa";
            bool retain = kind == "selected" || kind == "paragraph";
            Check(Native.GetForegroundWindow() == owner, "fixture still owns foreground before setup");
            Seed(app, document, note, input, kind == "mixed");
            Pane(window, view, story);
            int offset = kind == "inside" ? 10 : retain ? 8 : 8 + input.Length;
            object range = NoteRange(note, offset, retain ? input.Length : 0);
            try
            {
                Call(range, "Select");
            }
            finally
            {
                Free(range);
            }

            Thread.Sleep(100);
            int[] focus = Native.FocusIdentity();
            Func<bool> context = () => Native.GetForegroundWindow() == owner && EditGuard.SameFocus(focus, Native.FocusIdentity());
            Check(context() && WordPasteOptions.DocumentFocused(owner), "native note editor has stable writable focus");
            string[] original = Oracle(document);
            int index = story == 2 ? 1 : 3;
            Check(original[index] == "Before. " + input + " After.", "independent XML sees exact seeded note; observed=" + new JavaScriptSerializer().Serialize(original));
            var originalFonts = Fonts(note, original[index].Length);
            Set(document, "TrackRevisions", tracking);
            SafeEdit edit;
            if (retain)
            {
                bool present;
                edit = SafeEdit.ReadSelected(owner, out present);
                Check(present && edit != null, "native selected note text is discoverable");
                Check(edit.OwnExistingSelection(context), "selected native note retains ownership");
            }
            else if (kind == "expansion")
            {
                edit = SafeEdit.BehindCaret(owner, input);
                Check(edit != null && edit.AtOwnedCaret(), "trigger is discovered immediately behind owned caret");
                Check(edit.Select(context), "trigger selection is verified natively");
            }
            else
            {
                var target = SafeEdit.ReadCaret(owner, kind == "letter");
                Check(target != null && target.Edit != null && target.Text == input, "native caret discovery returns the exact word/letter");
                edit = target.Edit;
                Check(edit.AtOwnedCaret() && edit.Select(context), "native note caret can select its owned target without keyboard fallback");
            }

            Check(edit.Expected == input && edit.NativeNoteSelection != null && edit.ExactSelection(), "target is backed by the new native note ownership proof");
            WordSelection.ReplayAnchor replay = null;
            try
            {
                bool handled;
                ItalicSpan[] italics = kind == "letter" || kind == "mixed" ? null : new[]
                {
                    new ItalicSpan(0, output.Length)
                };
                bool replaced = kind == "expansion" ? WordSelection.ReplaceExpansion(owner, input, output, context, out handled, italics, retain, captureReplay: value => replay = value, nativeSelection: edit.NativeNoteSelection) : WordSelection.Replace(owner, input, output, context, out handled, italics, retain, kind == "balarama" ? "Balaram" : null, captureReplay: value => replay = value, nativeSelection: edit.NativeNoteSelection);
                Check(replaced && handled, "production native replacement commits");
                Check(replay != null && replay.Resume(output, retain, false), "native continuation finalizes its grouped undo record");
                string[] converted = Oracle(document);
                Check(tracking ? Revisions(note) > 0 : Revisions(note) == 0, "note revisions follow the requested tracking state");
                for (int n = 0; n < original.Length; n++)
                    Check(converted[n] == (n == index ? "Before. " + output + " After." : original[n]), "converted note and all body/neighbor stories have exact expected text: " + n);
                var afterFonts = Fonts(note, converted[index].Length);
                for (int n = 0; n < 8; n++)
                    Check(afterFonts[n] == originalFonts[n], "prefix formatting is untouched: " + n);
                for (int n = 0; n < 7; n++)
                    Check(afterFonts[8 + output.Length + n] == originalFonts[8 + input.Length + n], "suffix formatting is untouched: " + n);
                if (kind == "mixed")
                    for (int n = 0; n < input.Length; n++)
                        Check(afterFonts[8 + n] == originalFonts[8 + n], "mixed-font replacement preserves original character formatting: " + n);
                Check(context(), "same native focus owns continued typing and undo");
                object selection = Get(app, "Selection"), record = Get(app, "UndoRecord");
                try
                {
                    if (retain)
                        Call(selection, "Collapse", 0);
                    Call(record, "StartCustomRecord", "Continued scratch typing");
                    try
                    {
                        Call(selection, "TypeText", "z");
                    }
                    finally
                    {
                        Call(record, "EndCustomRecord");
                    }

                    Check(Oracle(document)[index] == "Before. " + output + "z After.", "continued native typing lands after the converted target");
                    Check(Convert.ToBoolean(Call(document, "Undo", 1)), "continued typing undoes separately");
                    Check(Oracle(document).SequenceEqual(converted), "typing undo leaves the conversion intact");
                }
                finally
                {
                    Free(record);
                    Free(selection);
                }

                Check(context() && Convert.ToBoolean(Call(document, "Undo", 1)), "one conversion undo succeeds while owning original native focus");
                Check(Oracle(document).SequenceEqual(original), "one conversion undo restores exact note text and untouched neighboring stories");
                Check(Fonts(note, original[index].Length).SequenceEqual(originalFonts), "one conversion undo restores all original note formatting");
                Check(Revisions(note) == 0, "conversion undo restores original note revision history");
                Check(Convert.ToBoolean(Call(document, "Undo", 1)), "earlier undo history survives native conversion");
                string[] earlier = Oracle(document);
                Check(earlier[index] == "Before. " + input + " After?", "second conversion-history undo restores the earlier scratch edit");
                samples.Add(new { key = current, status = "passed", checks = checks - firstCheck });
                Console.WriteLine("PASS " + current + " checks=" + (checks - firstCheck));
            }
            finally
            {
                if (replay != null)
                    replay.FinishRecord();
            }
        }

        static void Ownership(object document, object window, object note, object neighbor, IntPtr owner, int view, int story)
        {
            current = (view == 1 ? "Draft" : "Outline") + "/" + (story == 2 ? "footnote" : "endnote") + "/ownership";
            Pane(window, view, story);
            object range = NoteRange(note, 13, 0);
            try
            {
                Call(range, "Select");
            }
            finally
            {
                Free(range);
            }

            var target = SafeEdit.ReadCaret(owner, false);
            Check(target != null && target.Edit.NativeNoteSelection != null, "ownership test captures a native note target");
            string[] original = Oracle(document);
            range = NoteRange(neighbor, 0, 0);
            try
            {
                Call(range, "Select");
            }
            finally
            {
                Free(range);
            }

            Func<bool> context = () => Native.GetForegroundWindow() == owner;
            Check(!target.Edit.Select(context) && !target.Edit.ExactSelection(), "another note cannot inherit a stale native target");
            Check(Oracle(document).SequenceEqual(original), "refused neighboring-note selection changes no text");
            object panes = Get(window, "Panes"), body = Call(panes, "Item", 1);
            try
            {
                Call(body, "Activate");
            }
            finally
            {
                Free(body);
                Free(panes);
            }

            Check(!target.Edit.Select(context) && !target.Edit.ExactSelection(), "body pane cannot inherit a stale note target");
            Check(Oracle(document).SequenceEqual(original), "refused body-pane selection changes no text");
            Pane(window, view == 1 ? 2 : 1, story);
            range = NoteRange(note, 13, 0);
            try
            {
                Call(range, "Select");
            }
            finally
            {
                Free(range);
            }

            Check(!target.Edit.Select(context), "a view change invalidates the old note target");
            Console.WriteLine("PASS " + current);
        }

        [STAThread]
        public static int Main(string[] args)
        {
            if (args.Length != 3 || args[0] != "--desktop")
                return 2;
            string root = Path.GetFullPath(args[1]);
            scratch = Path.GetFullPath(args[2]);
            if (!scratch.StartsWith(Path.Combine(root, "out", "word-notes-live") + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase) || Directory.Exists(scratch))
                return 2;
            Directory.CreateDirectory(scratch);
            uint before = Native.GetClipboardSequenceNumber(), pid = 0;
            int[] existing = Process.GetProcessesByName("WINWORD").Select(p => p.Id).ToArray();
            object app = null, documents = null, document = null, window = null;
            var notes = new List<object>();
            bool owned = false;
            try
            {
                current = "setup";
                WordSelection.Trace = Trace;
                SafeEdit.Trace = Trace;
                WordApplication.Trace = Trace;
                app = Activator.CreateInstance(Type.GetTypeFromProgID("Word.Application", true));
                documents = Get(app, "Documents");
                Check(Convert.ToInt32(Get(documents, "Count")) == 0, "new Word instance has no existing documents");
                document = Call(documents, "Add");
                window = Get(document, "ActiveWindow");
                IntPtr owner = new IntPtr(Convert.ToInt64(Get(window, "Hwnd")));
                Native.GetWindowThreadProcessId(owner, out pid);
                Check(pid != 0 && !existing.Contains((int)pid), "Word process is newly created and exclusively owned");
                owned = true;
                File.WriteAllText(Path.Combine(scratch, "owned-process.json"), new JavaScriptSerializer().Serialize(new { pid = pid, hwnd = owner.ToInt64(), preexisting_word_pids = existing }));
                Set(app, "DisplayAlerts", 0);
                Set(document, "TrackRevisions", false);
                object content = Get(document, "Content");
                try
                {
                    Set(content, "Text", "Disposable KeyJaya Word notes fixture. Body and neighboring notes must stay unchanged.");
                }
                finally
                {
                    Free(content);
                }

                notes.Add(AddNote(document, "Footnotes", 12, "initial target"));
                notes.Add(AddNote(document, "Footnotes", 24, "Untouched footnote neighbor."));
                notes.Add(AddNote(document, "Endnotes", 36, "initial target"));
                notes.Add(AddNote(document, "Endnotes", 48, "Untouched endnote neighbor."));
                Call(document, "SaveAs2", Path.Combine(scratch, "disposable-notes.docx"));
                Set(app, "Visible", true);
                Call(app, "Activate");
                Native.SetForegroundWindow(owner);
                Thread.Sleep(150);
                Check(Native.GetForegroundWindow() == owner, "owned Word window is foreground");
                foreach (int view in new[]
                {
                    1,
                    2
                }

                )
                    foreach (int story in new[]
                    {
                        2,
                        3
                    }

                    )
                    {
                        foreach (bool tracking in new[]
                        {
                            false,
                            true
                        }

                        )
                            foreach (string kind in new[]
                            {
                                "end",
                                "inside",
                                "selected",
                                "paragraph",
                                "letter",
                                "expansion",
                                "balarama",
                                "mixed"
                            }

                            )
                                Execute(app, document, window, notes[story == 2 ? 0 : 2], notes[story == 2 ? 1 : 3], owner, view, story, tracking, kind);
                        Ownership(document, window, notes[story == 2 ? 0 : 2], notes[story == 2 ? 1 : 3], owner, view, story);
                    }

                Check(samples.Count == 64, "all four pane/view combinations execute the complete edit and undo matrix");
                Check(Native.GetClipboardSequenceNumber() == before, "native note tests never change clipboard data");
                SaveReport("passed", pid, before);
                return 0;
            }
            catch (Exception failure)
            {
                if (owned && document != null)
                {
                    try
                    {
                        File.WriteAllText(Path.Combine(scratch, "failure-flat-opc.xml"), Convert.ToString(Get(document, "WordOpenXML")));
                    }
                    catch (Exception)
                    {
                    }
                }

                SaveReport("failed", pid, before, failure.ToString());
                Console.WriteLine(failure);
                return 1;
            }
            finally
            {
                foreach (object note in notes)
                    Free(note);
                Free(window);
                Free(document);
                Free(documents);
                if (owned && app != null)
                {
                    try
                    {
                        Call(app, "Quit", 0);
                    }
                    catch (Exception)
                    {
                    }
                }

                Free(app);
            }
        }
    }
}
