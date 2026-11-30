// Draft/Outline note panes advertise TextPattern but GetSelection can return
// E_FAIL. Read their active native story without relaxing the Word focus guard.
using System;
using System.Collections.Generic;
using System.Text;

namespace KeyJaya
{
    public static partial class WordSelection
    {
        static T NoteRead<T>(Func<T> read, T refused)
        {
            try
            {
                return read();
            }
            catch (Exception)
            {
                return refused;
            }
        }

        internal static bool NotePane(int bodyView, int pane, int split, int story)
        {
            return (bodyView == 1 || bodyView == 2) && pane == 2 && (split == 7 && story == 2 || split == 8 && story == 3);
        }

        internal static bool NoteText(string text)
        {
            if (text == null || text.Length > 200000)
                return false;
            foreach (char c in text)
                if (char.IsControl(c) && c != '\n' && c != '\t')
                    return false;
            return true;
        }

        internal static bool NoteResultSelection(int a, int b, int start, int end, int caretEnd)
        {
            return start >= 0 && end >= start && caretEnd >= end && (a == start && b == end || a == b && a >= start && b <= caretEnd);
        }

        internal static bool WithinNote(int a, int b, int start, int end)
        {
            return start >= 0 && end > start && a >= start && a < end && b >= a && b <= end;
        }

        internal static bool NoteTail(string raw, string visible, string expected)
        {
            return NoteText(raw) && visible != null && expected != null && visible == expected;
        }

        internal static int FindNote(int count, int a, int b, Func<int, int[]> bounds)
        {
            if (count < 1 || a < 0 || b < a)
                return 0;
            int first = 1, last = count;
            for (int attempt = 0; first <= last && attempt < 32; attempt++)
            {
                int index = first + (last - first) / 2;
                int[] span = bounds(index);
                if (span == null || span.Length != 2 || span[0] < 0 || span[1] <= span[0])
                    return 0;
                if (a < span[0])
                    last = index - 1;
                else if (a >= span[1])
                    first = index + 1;
                else
                    return WithinNote(a, b, span[0], span[1]) ? index : 0;
            }

            return 0;
        }

        static int[] NoteBounds(object notes, int index)
        {
            object note = null, range = null;
            try
            {
                note = Call(notes, "Item", index);
                range = Get(note, "Range");
                return new[]
                {
                    Convert.ToInt32(Get(range, "Start")),
                    Convert.ToInt32(Get(range, "End"))
                };
            }
            finally
            {
                Free(range);
                Free(note);
            }
        }

        static int[] NoteFacts(object document, int story, int index)
        {
            object notes = null, note = null, range = null, reference = null;
            try
            {
                notes = Get(document, story == 2 ? "Footnotes" : "Endnotes");
                if (index < 1 || index > Convert.ToInt32(Get(notes, "Count")))
                    return null;
                note = Call(notes, "Item", index);
                range = Get(note, "Range");
                reference = Get(note, "Reference");
                if (Convert.ToInt32(Get(range, "StoryType")) != story || Convert.ToInt32(Get(reference, "StoryType")) != 1)
                    return null;
                return new[]
                {
                    Convert.ToInt32(Get(range, "Start")),
                    Convert.ToInt32(Get(range, "End")),
                    Convert.ToInt32(Get(reference, "Start")),
                    Convert.ToInt32(Get(reference, "End"))
                };
            }
            finally
            {
                Free(reference);
                Free(range);
                Free(note);
                Free(notes);
            }
        }

        // Prove the range already held by the transaction, not merely whatever
        // selection a second Word binding happens to observe at that instant.
        internal static bool VerifyNoteRange(object document, object range, int story, int a, int b, Func<object, int, int, int, bool> proof)
        {
            return NoteRead(() =>
            {
                object rangeDocument = null;
                using (var identity = new DocumentOwner(document))
                    try
                    {
                        rangeDocument = Get(range, "Document");
                        if (!identity.Matches(rangeDocument) || Convert.ToInt32(Get(range, "StoryType")) != story || Convert.ToInt32(Get(range, "Start")) != a || Convert.ToInt32(Get(range, "End")) != b || !proof(rangeDocument, story, a, b))
                            return false;
                        Free(rangeDocument);
                        rangeDocument = null;
                        rangeDocument = Get(range, "Document");
                        return identity.Matches(rangeDocument) && Convert.ToInt32(Get(range, "StoryType")) == story && Convert.ToInt32(Get(range, "Start")) == a && Convert.ToInt32(Get(range, "End")) == b;
                    }
                    finally
                    {
                        Free(rangeDocument);
                    }
            }, false);
        }

        internal sealed class NoteSession : IDisposable
        {
            readonly List<object> references = new List<object>();
            internal readonly IntPtr Owner;
            internal object Application, Window, Pane, View, BodyView, Selection, Scope, Document;
            internal int BodyKind, PaneIndex, Split, Story, A, B;
            internal int NoteIndex, NoteStart, NoteEnd, ReferenceStart, ReferenceEnd;
            internal int[] Focus;
            internal NoteSession(IntPtr owner)
            {
                Owner = owner;
            }

            internal object Keep(object value)
            {
                references.Add(value);
                return value;
            }

            internal bool Stable(int a, int b)
            {
                object range = null, pane = null, document = null, scopeDocument = null, window = null, selection = null, view = null;
                try
                {
                    if (!OwnedTextAnchor.Foreground(Application, Owner) || !EditGuard.SameFocus(Focus, Native.FocusIdentity()) || !WordPasteOptions.DocumentFocused(Owner) || Convert.ToInt32(Get(BodyView, "Type")) != BodyKind)
                        return false;
                    window = Get(Application, "ActiveWindow");
                    if (Convert.ToInt64(Get(window, "Hwnd")) != Convert.ToInt64(Get(Window, "Hwnd")))
                        return false;
                    pane = Get(window, "ActivePane");
                    view = Get(window, "View");
                    selection = Get(Application, "Selection");
                    range = Get(selection, "Range");
                    document = Get(selection, "Document");
                    scopeDocument = Get(range, "Document");
                    int type = Convert.ToInt32(Get(selection, "Type"));
                    using (var identity = new DocumentOwner(Document))
                    {
                        if (!identity.Matches(document) || !identity.Matches(scopeDocument))
                            return false;
                        int[] note = NoteFacts(document, Story, NoteIndex);
                        return note != null && note[0] == NoteStart && note[1] == NoteEnd && note[2] == ReferenceStart && note[3] == ReferenceEnd && WithinNote(a, b, NoteStart, NoteEnd) && type == (a == b ? 1 : 2) && Convert.ToInt32(Get(view, "SplitSpecial")) == Split && Convert.ToInt32(Get(pane, "Index")) == PaneIndex && Convert.ToInt32(Get(range, "StoryType")) == Story && Convert.ToInt32(Get(range, "Start")) == a && Convert.ToInt32(Get(range, "End")) == b && !Convert.ToBoolean(Get(document, "ReadOnly")) && Convert.ToInt32(Get(document, "ProtectionType")) == -1 && EditGuard.SameFocus(Focus, Native.FocusIdentity());
                    }
                }
                finally
                {
                    Free(document);
                    Free(scopeDocument);
                    Free(range);
                    Free(pane);
                    Free(view);
                    Free(selection);
                    Free(window);
                }
            }

            public void Dispose()
            {
                for (int n = references.Count - 1; n >= 0; n--)
                    Free(references[n]);
            }
        }

        static NoteSession OpenNote(IntPtr owner, out bool handled)
        {
            handled = false;
            NoteSession session = null;
            try
            {
                if (!WordPasteOptions.IsWord(owner) || owner != Native.GetForegroundWindow() || WordSearchField.NativeFocused(owner))
                    return null;
                int[] focus = Native.FocusIdentity();
                if (focus == null || focus.Length != 6)
                    return null;
                IntPtr host = new IntPtr(unchecked((uint)focus[4]) | ((long)focus[5] << 32));
                var name = new StringBuilder(64);
                Native.GetClassName(host, name, name.Capacity);
                uint process;
                Native.GetWindowThreadProcessId(host, out process);
                if (host == IntPtr.Zero || name.ToString() != "_WwG" || process != unchecked((uint)focus[2]) || WordPasteOptions.Owner(host) != owner)
                    return null;
                session = new NoteSession(owner)
                {
                    Focus = focus
                };
                session.Application = session.Keep(WordApplication.ForWindow(owner));
                if (session.Application == null || !OwnedTextAnchor.Foreground(session.Application, owner))
                    return null;
                session.Window = session.Keep(Get(session.Application, "ActiveWindow"));
                session.Pane = session.Keep(Get(session.Window, "ActivePane"));
                session.View = session.Keep(Get(session.Window, "View"));
                session.PaneIndex = Convert.ToInt32(Get(session.Pane, "Index"));
                session.Split = Convert.ToInt32(Get(session.View, "SplitSpecial"));
                if (session.PaneIndex != 2 || session.Split != 7 && session.Split != 8)
                    return null;
                // A known notes surface must never fall through to a stale body
                // provider if subsequent native metadata is unavailable.
                handled = true;
                object panes = session.Keep(Get(session.Window, "Panes"));
                object body = session.Keep(Call(panes, "Item", 1));
                session.BodyView = session.Keep(Get(body, "View"));
                session.Selection = session.Keep(Get(session.Application, "Selection"));
                session.Scope = session.Keep(Get(session.Selection, "Range"));
                session.BodyKind = Convert.ToInt32(Get(session.BodyView, "Type"));
                session.Story = Convert.ToInt32(Get(session.Scope, "StoryType"));
                if (!NotePane(session.BodyKind, session.PaneIndex, session.Split, session.Story))
                    return null;
                session.Document = session.Keep(Get(session.Selection, "Document"));
                session.A = Convert.ToInt32(Get(session.Scope, "Start"));
                session.B = Convert.ToInt32(Get(session.Scope, "End"));
                // Inspect only range metadata in this document, using a bounded
                // binary search. Text from neighboring notes is never read.
                object notes = session.Keep(Get(session.Document, session.Story == 2 ? "Footnotes" : "Endnotes"));
                session.NoteIndex = FindNote(Convert.ToInt32(Get(notes, "Count")), session.A, session.B, index => NoteBounds(notes, index));
                int[] note = NoteFacts(session.Document, session.Story, session.NoteIndex);
                if (note == null)
                    return null;
                session.NoteStart = note[0];
                session.NoteEnd = note[1];
                session.ReferenceStart = note[2];
                session.ReferenceEnd = note[3];
                int type = Convert.ToInt32(Get(session.Selection, "Type"));
                if (type != (session.A == session.B ? 1 : 2) || !session.Stable(session.A, session.B))
                    return null;
                NoteSession accepted = session;
                session = null;
                return accepted;
            }
            catch (Exception)
            {
                return null;
            }
            finally
            {
                if (session != null)
                    session.Dispose();
            }
        }

        internal static NoteSnapshot ReadNote(IntPtr owner, out bool handled, int contextLength = 321)
        {
            using (var session = OpenNote(owner, out handled))
            {
                if (session == null)
                    return null;
                object context = null;
                NoteSnapshot result = null;
                try
                {
                    if (session.B < session.A || session.B - session.A > 200000 || contextLength < 0 || contextLength > 200000)
                        return null;
                    int first = session.NoteStart, last = session.NoteEnd;
                    int a = (int)Math.Max(first, (long)session.A - contextLength);
                    int b = (int)Math.Min(last, (long)session.B + 321);
                    if (a > session.A || b < session.B || b - a > 400000)
                        return null;
                    context = Range(session.Scope, a, b);
                    var map = Visible(context);
                    if (map == null)
                        return null;
                    result = new NoteSnapshot(session, map);
                    int begin = map.VisibleOffset(session.A), end = map.VisibleOffset(session.B);
                    if (!result.Target(begin, end, session.A, session.B) || !result.Describe(session) || !session.Stable(session.A, session.B))
                        return null;
                    NoteSnapshot accepted = result;
                    result = null;
                    return accepted;
                }
                catch (Exception)
                {
                    return null;
                }
                finally
                {
                    if (result != null)
                        result.Release();
                    Free(context);
                }
            }
        }

        // A snapshot retains only document identity and immutable coordinates/text.
        // Every read, selection and restoration binds again in the caller's apartment.
        internal sealed class NoteSnapshot
        {
            internal readonly IntPtr Owner;
            internal readonly int Story, Pane, BodyView, Split, SelectionStart, SelectionEnd;
            internal readonly int NoteIndex, NoteStart, NoteEnd, ReferenceStart, ReferenceEnd;
            readonly int[] focus;
            readonly DocumentOwner identity;
            readonly int documentKey;
            readonly VisibleMap context;
            int begin, end;
            internal int Start, End, Offset;
            internal string Text, Font, Tail = "";
            internal bool Mixed;
            internal NoteSnapshot(NoteSession session, VisibleMap map)
            {
                Owner = session.Owner;
                Story = session.Story;
                Pane = session.PaneIndex;
                BodyView = session.BodyKind;
                Split = session.Split;
                SelectionStart = session.A;
                SelectionEnd = session.B;
                NoteIndex = session.NoteIndex;
                NoteStart = session.NoteStart;
                NoteEnd = session.NoteEnd;
                ReferenceStart = session.ReferenceStart;
                ReferenceEnd = session.ReferenceEnd;
                focus = (int[])session.Focus.Clone();
                identity = new DocumentOwner(session.Document);
                documentKey = session.Document.GetHashCode();
                context = map;
            }

            ~NoteSnapshot()
            {
                try
                {
                    Release();
                }
                catch (Exception)
                {
                }
            }

            internal void Release()
            {
                if (identity != null)
                    identity.Dispose();
                GC.SuppressFinalize(this);
            }

            internal string Key
            {
                get
                {
                    return Owner + ":" + documentKey + ":" + Story + ":" + NoteIndex + ":" + ReferenceStart + ":" + Start;
                }
            }

            internal string ThroughWord
            {
                get
                {
                    return context.Value.Substring(ContextStart(), end - ContextStart());
                }
            }

            int ContextStart()
            {
                int first = begin;
                while (first > 0 && NoteText(context.Value[first - 1].ToString()) && context.Value[first - 1] != '\n')
                    first--;
                return first;
            }

            internal bool Owns(NoteSession session)
            {
                return session != null && Owner == session.Owner && Story == session.Story && Pane == session.PaneIndex && BodyView == session.BodyKind && Split == session.Split && NoteIndex == session.NoteIndex && NoteStart == session.NoteStart && ReferenceStart == session.ReferenceStart && ReferenceEnd == session.ReferenceEnd && EditGuard.SameFocus(focus, session.Focus) && identity.Matches(session.Document);
            }

            internal bool BoundIdentity(object document, int story, int a, int b)
            {
                return Story == story && Start == a && End == b && identity.Matches(document);
            }

            internal bool BoundSelection(object document, int story, int a, int b)
            {
                return NoteRead(() => BoundIdentity(document, story, a, b) && Matches(false), false);
            }

            internal bool Target(int first, int last, int nativeFirst = -1, int nativeLast = -1)
            {
                if (first < 0 || last < first || last > context.Value.Length || !NoteText(context.Value.Substring(first, last - first)))
                    return false;
                begin = first;
                end = last;
                Text = context.Value.Substring(first, last - first);
                Start = nativeFirst < 0 ? context.NativeOffset(first) : nativeFirst;
                End = nativeLast < 0 ? context.NativeEnd(last) : nativeLast;
                return Start >= context.Start && End >= Start && End <= context.End && WithinNote(Start, End, NoteStart, NoteEnd);
            }

            bool TargetMatches(NoteSession session, out VisibleMap map)
            {
                map = null;
                object range = null;
                try
                {
                    range = Range(session.Scope, Start, End);
                    // Hidden deleted text must not conceal a structural note/field mark.
                    if (Convert.ToInt32(Get(range, "Start")) != Start || Convert.ToInt32(Get(range, "End")) != End || !WithinNote(Start, End, session.NoteStart, session.NoteEnd) || !NoteText(WordSelection.Text(range)))
                        return false;
                    map = Visible(range);
                    return map != null && map.Value == Text;
                }
                finally
                {
                    Free(range);
                }
            }

            internal bool Describe(NoteSession session)
            {
                VisibleMap map;
                if (!Owns(session) || !TargetMatches(session, out map))
                    return false;
                object range = null, font = null;
                try
                {
                    range = Range(session.Scope, Start, End);
                    font = Get(range, "Font");
                    Font = Convert.ToString(Get(font, "Name"));
                    Mixed = string.IsNullOrEmpty(Font);
                    return true;
                }
                finally
                {
                    Free(font);
                    Free(range);
                }
            }

            internal bool Describe()
            {
                return NoteRead(DescribeCore, false);
            }

            bool DescribeCore()
            {
                bool handled;
                using (var session = OpenNote(Owner, out handled))
                    return Owns(session) && session.A == SelectionStart && session.B == SelectionEnd && Describe(session) && session.Stable(session.A, session.B);
            }

            internal string[] Fonts()
            {
                return NoteRead(FontsCore, (string[])null);
            }

            string[] FontsCore()
            {
                if (!Mixed)
                {
                    var names = new string[Text.Length];
                    for (int n = 0; n < names.Length; n++)
                        names[n] = Font;
                    return names;
                }

                bool handled;
                using (var session = OpenNote(Owner, out handled))
                {
                    VisibleMap map;
                    if (!Owns(session) || !TargetMatches(session, out map))
                        return null;
                    var names = new string[Text.Length];
                    var pending = new Stack<int[]>();
                    pending.Push(new[] { 0, names.Length });
                    int reads = 0;
                    // Divide mixed spans rather than issuing one COM read for
                    // every character in a long, mostly uniform selection.
                    while (pending.Count > 0)
                    {
                        if (++reads > 4096)
                            return null;
                        var span = pending.Pop();
                        int first = span[0], length = span[1];
                        if (length == 0)
                            continue;
                        object part = null, font = null;
                        try
                        {
                            int position = map.NativeOffset(first);
                            int stop = length == 1 ? position + 1 : map.NativeOffset(first + length);
                            part = Range(session.Scope, position, stop);
                            font = Get(part, "Font");
                            string name = Convert.ToString(Get(font, "Name"));
                            if (!string.IsNullOrEmpty(name))
                                for (int n = first; n < first + length; n++)
                                    names[n] = name;
                            else
                            {
                                if (length == 1)
                                    return null;
                                int half = length / 2;
                                pending.Push(new[] { first + half, length - half });
                                pending.Push(new[] { first, half });
                            }
                        }
                        finally
                        {
                            Free(font);
                            Free(part);
                        }
                    }

                    return session.Stable(session.A, session.B) ? names : null;
                }
            }

            internal bool Caret(bool letter, bool componentOnly)
            {
                return PlanCaret(letter, componentOnly) && Describe();
            }

            internal bool PlanCaret(bool letter, bool componentOnly)
            {
                if (SelectionStart != SelectionEnd)
                    return false;
                int caret = context.VisibleOffset(SelectionStart);
                if (letter)
                {
                    if (caret < 1 || !Target(caret - 1, caret, nativeLast: SelectionEnd) || !SingleLetters.Supported(Text))
                        return false;
                    Offset = Text.Length;
                }
                else
                {
                    var word = CaretWords.Locate(context.Value, caret, caret, componentOnly);
                    // A bounded native window can start/end inside a word when
                    // many deleted characters hide its visible continuation.
                    if (word == null || word.Start == 0 && context.Start > NoteStart || word.End == context.Value.Length && context.End < NoteEnd || !Target(word.Start, word.End))
                        return false;
                    Offset = word.Offset;
                    Tail = word.Tail;
                }

                return true;
            }

            internal bool Behind(string expected, bool letter, bool allowCase, bool arbitrary)
            {
                return PlanBehind(expected, letter, allowCase, arbitrary) && Describe();
            }

            internal bool PlanBehind(string expected, bool letter, bool allowCase, bool arbitrary)
            {
                if (SelectionStart != SelectionEnd || !NoteText(expected) || expected.Length == 0)
                    return false;
                int caret = context.VisibleOffset(SelectionStart), first = caret - expected.Length;
                if (first < 0)
                    return false;
                string observed = context.Value.Substring(first, expected.Length);
                if (observed != expected && !(allowCase && !letter && EditGuard.CaseEquivalent(expected, observed)))
                    return false;
                if (letter ? !SingleLetters.Supported(observed) : !arbitrary && (first == 0 && context.Start > NoteStart || caret == context.Value.Length && context.End < NoteEnd || !EditGuard.LeftBoundary(context.Value, first, observed) || !EditGuard.RightBoundary(context.Value, caret, observed)))
                    return false;
                Offset = observed.Length;
                return Target(first, caret, nativeLast: SelectionEnd);
            }

            internal bool Matches(bool captured)
            {
                return NoteRead(() => MatchesCore(captured), false);
            }

            bool MatchesCore(bool captured)
            {
                bool handled;
                using (var session = OpenNote(Owner, out handled))
                {
                    VisibleMap map;
                    int a = captured ? SelectionStart : Start, b = captured ? SelectionEnd : End;
                    return Owns(session) && session.A == a && session.B == b && TargetMatches(session, out map) && session.Stable(a, b);
                }
            }

            internal bool Current()
            {
                return NoteRead(CurrentCore, false);
            }

            bool CurrentCore()
            {
                bool handled;
                using (var session = OpenNote(Owner, out handled))
                    return Owns(session) && session.Stable(session.A, session.B);
            }

            internal bool SameStart(NoteSnapshot other)
            {
                return NoteRead(() => SameStartCore(other), false);
            }

            bool SameStartCore(NoteSnapshot other)
            {
                if (other == null || Owner != other.Owner || Story != other.Story || Start != other.Start)
                    return false;
                bool handled;
                using (var session = OpenNote(Owner, out handled))
                    return Owns(session) && other.Owns(session) && session.Stable(session.A, session.B);
            }

            bool Move(int a, int b, bool restore, Func<bool> check)
            {
                return NoteRead(() => MoveCore(a, b, restore, check), false);
            }

            bool MoveCore(int a, int b, bool restore, Func<bool> check)
            {
                bool handled;
                using (var session = OpenNote(Owner, out handled))
                {
                    VisibleMap map;
                    if (!Owns(session) || !WithinNote(a, b, session.NoteStart, session.NoteEnd) || !TargetMatches(session, out map))
                        return false;
                    bool captured = session.A == SelectionStart && session.B == SelectionEnd;
                    bool selected = session.A == Start && session.B == End;
                    bool within = restore && session.A == session.B && session.A >= Start && session.B <= End;
                    if (!captured && !selected && !within || check != null && !check() || !session.Stable(session.A, session.B))
                        return false;
                    if (b > End)
                    {
                        object gap = null;
                        try
                        {
                            gap = Range(session.Scope, End, b);
                            var tail = Visible(gap);
                            if (tail == null || !NoteTail(WordSelection.Text(gap), tail.Value, Tail))
                                return false;
                        }
                        finally
                        {
                            Free(gap);
                        }
                    }

                    object range = null;
                    try
                    {
                        range = Range(session.Scope, a, b);
                        if (Convert.ToInt32(Get(range, "Start")) != a || Convert.ToInt32(Get(range, "End")) != b || Convert.ToInt32(Get(range, "StoryType")) != Story || check != null && !check() || !session.Stable(session.A, session.B))
                            return false;
                        Call(range, "Select");
                        return session.Stable(a, b) && (check == null || check());
                    }
                    finally
                    {
                        Free(range);
                    }
                }
            }

            internal bool Select(Func<bool> check = null)
            {
                return Move(Start, End, false, check);
            }

            internal bool Restore(Func<bool> check = null)
            {
                return Move(SelectionStart, SelectionEnd, true, check);
            }

            internal NoteSnapshot Replacement(string output)
            {
                if (!NoteText(output))
                    return null;
                bool handled;
                var fresh = ReadNote(Owner, out handled, (int)Math.Min(200000L, output.Length * 4L + 1024));
                if (fresh == null)
                    return null;
                if (!fresh.PlanResult(output, Start, Tail) || !SameStart(fresh) || !fresh.Describe())
                {
                    fresh.Release();
                    return null;
                }

                return fresh;
            }

            internal bool PlanResult(string output, int originalStart, string tail)
            {
                if (!NoteText(output) || !NoteText(tail))
                    return false;
                bool selected = SelectionStart != SelectionEnd && SelectionStart == originalStart && Text == output;
                int first = context.VisibleOffset(originalStart), last = first + output.Length;
                int tailEnd = last;
                if (first >= 0 && last >= 0 && last <= context.Value.Length && tail.Length <= context.Value.Length - last && context.Value.Substring(last, tail.Length) == tail)
                    tailEnd += tail.Length;
                if (!Target(first, last, originalStart, selected ? SelectionEnd : -1) || Text != output || !NoteResultSelection(SelectionStart, SelectionEnd, Start, End, context.NativeOffset(tailEnd)))
                    return false;
                Offset = context.VisibleOffset(SelectionStart) - first;
                Tail = tail;
                return true;
            }

            internal bool Position(string output, int offset, Func<bool> check)
            {
                if (offset < 0 || offset > output.Length + Tail.Length || check != null && !check())
                    return false;
                var fresh = Replacement(output);
                if (fresh == null)
                    return false;
                try
                {
                    int extra = Math.Max(0, offset - output.Length);
                    if (fresh.end + extra > fresh.context.Value.Length || extra > 0 && (Tail.Length != extra || fresh.context.Value.Substring(fresh.end, extra) != Tail))
                        return false;
                    int position = fresh.SelectionStart == fresh.SelectionEnd && fresh.Offset == offset ? fresh.SelectionStart : offset == output.Length ? fresh.End : fresh.context.NativeOffset(fresh.begin + offset);
                    return fresh.Move(position, position, true, check);
                }
                finally
                {
                    fresh.Release();
                }
            }
        }
    }
}
