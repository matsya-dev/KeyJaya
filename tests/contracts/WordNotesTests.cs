// Native note discovery plans and ownership refusal boundaries; no desktop input.
using System;

namespace KeyJaya
{
    internal static class WordNotesTests
    {
        sealed class BoundRange
        {
            public object Document { get; set; }
            public int StoryType { get; set; }
            public int Start { get; set; }
            public int End { get; set; }
        }

        static WordSelection.NoteSession Session(object document, int caret, int story = 2, int view = 1)
        {
            return new WordSelection.NoteSession(new IntPtr(42))
            {
                Document = document,
                Story = story,
                BodyKind = view,
                PaneIndex = 2,
                Split = story == 2 ? 7 : 8,
                A = caret,
                B = caret,
                NoteIndex = 1,
                NoteStart = 100,
                NoteEnd = 200,
                ReferenceStart = 10,
                ReferenceEnd = 11,
                Focus = new[]
                {
                    42,
                    0,
                    123,
                    456,
                    789,
                    0
                }
            };
        }

        public static int Run()
        {
            int passed = 0;
            Action<bool, string> check = (value, message) =>
            {
                if (!value)
                    throw new Exception(message);
                passed++;
            };
            object document = new object ();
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
                    check(WordSelection.NotePane(view, 2, story == 2 ? 7 : 8, story), "Both native note kinds route in Draft/Outline");
                    const string text = "\u0002 Krishna remainder\n";
                    var map = WordSelection.VisibleMap.Create(text, 100, 100 + text.Length, new int[0], new int[0]);
                    var current = Session(document, 105, story, view);
                    var snapshot = new WordSelection.NoteSnapshot(current, map);
                    try
                    {
                        check(snapshot.PlanCaret(false, false) && snapshot.Text == "Krishna" && snapshot.Offset == 3 && snapshot.Start == 102 && snapshot.End == 109, "A caret inside a note word owns the complete word and its native positions");
                        check(snapshot.ThroughWord == " Krishna", "Styling context stops at the note marker");
                        check(snapshot.Owns(Session(document, 105, story, view)), "Same document/pane/native focus retains ownership");
                        check(!snapshot.Owns(Session(new object (), 105, story, view)), "Identical note text in another document grants no ownership");
                        var changed = Session(document, 105, story, view);
                        changed.Focus[4]++;
                        check(!snapshot.Owns(changed), "Switching native editors retires the snapshot");
                        changed = Session(document, 105, story, view);
                        changed.PaneIndex = 1;
                        check(!snapshot.Owns(changed), "Body pane cannot inherit a note target");
                        changed = Session(document, 105, story == 2 ? 3 : 2, view);
                        check(!snapshot.Owns(changed), "Footnote/endnote switches retire ownership");
                        changed = Session(document, 105, story, view == 1 ? 2 : 1);
                        check(!snapshot.Owns(changed), "View changes require a new observation");
                        changed = Session(document, 105, story, view);
                        changed.NoteIndex++;
                        check(!snapshot.Owns(changed), "Another note with identical text cannot own this snapshot");
                        changed = Session(document, 105, story, view);
                        changed.ReferenceStart++;
                        check(!snapshot.Owns(changed), "Moving the body reference invalidates the note identity");
                        changed = Session(document, 105, story, view);
                        changed.NoteEnd++;
                        check(snapshot.Owns(changed), "The owned note can grow during its own replacement");
                        check(snapshot.BoundIdentity(document, story, 102, 109), "Transaction target agrees with the captured document/story/range");
                        check(!snapshot.BoundIdentity(new object (), story, 102, 109) && !snapshot.BoundIdentity(document, story, 103, 109), "A rebound transaction cannot substitute another document or matching-text range");
                        current.Focus[4]++;
                        check(!snapshot.Owns(current) && snapshot.Owns(Session(document, 105, story, view)), "Snapshot focus identity is not aliased to mutable discovery metadata");
                        check(!snapshot.Target(0, 9), "A selected reference mark is never a text replacement target");
                    }
                    finally
                    {
                        snapshot.Release();
                    }

                    current = Session(document, 109, story, view);
                    snapshot = new WordSelection.NoteSnapshot(current, map);
                    try
                    {
                        check(snapshot.PlanBehind("Krishna", false, false, false) && snapshot.Start == 102 && snapshot.End == 109, "Trigger discovery uses exact text behind the native caret");
                        check(!snapshot.PlanBehind("krishna", false, false, false), "Case differences require explicit permission");
                        check(snapshot.PlanBehind("krishna", false, true, false) && snapshot.Text == "Krishna", "Case-permitted discovery retains the actual source text");
                        check(!snapshot.PlanBehind("rishna", false, false, false), "A suffix inside a word cannot become a trigger");
                        check(snapshot.PlanCaret(true, false) && snapshot.Text == "a" && snapshot.Start == 108, "Letter discovery owns one native character");
                    }
                    finally
                    {
                        snapshot.Release();
                    }
                }

            foreach (int view in new[]
            {
                0,
                3,
                4,
                5,
                6,
                7
            }

            )
                check(!WordSelection.NotePane(view, 2, 7, 2), "Other views retain their existing readers");
            foreach (int pane in new[]
            {
                0,
                1,
                3
            }

            )
                check(!WordSelection.NotePane(1, pane, 7, 2), "Only the verified secondary pane qualifies");
            foreach (int story in new[]
            {
                1,
                4,
                5,
                12,
                13,
                14,
                15,
                16,
                17
            }

            )
                check(!WordSelection.NotePane(1, 2, 7, story), "Body, comments and note separator stories are excluded");
            check(!WordSelection.NotePane(1, 2, 8, 2) && !WordSelection.NotePane(2, 2, 7, 3), "Split kind must match the native story");
            foreach (string invalid in new[]
            {
                "\0",
                "\u0002",
                "\a",
                "\r",
                "\u0013FIELD\u0014value\u0015"
            }

            )
                check(!WordSelection.NoteText(invalid), "Structural controls cannot enter a native note target");
            check(WordSelection.NoteText("line one\nline two\tKṛṣṇa"), "Paragraphs, tabs and diacritics remain text");
            check(WordSelection.NoteResultSelection(10, 17, 10, 17, 19), "Only the complete owned result may remain selected");
            check(WordSelection.NoteResultSelection(13, 13, 10, 17, 19), "Caret restoration preserves a position inside the converted word");
            check(WordSelection.NoteResultSelection(19, 19, 10, 17, 19), "Verified trailing punctuation can retain the caret");
            check(!WordSelection.NoteResultSelection(20, 20, 10, 17, 19) && !WordSelection.NoteResultSelection(9, 9, 10, 17, 19), "Neighboring text cannot own replacement recovery");
            check(!WordSelection.NoteResultSelection(11, 17, 10, 17, 19) && !WordSelection.NoteResultSelection(10, 19, 10, 17, 19), "Partial or extended result selections are rejected");
            // Deleted characters change native offsets without changing the word.
            const string revised = "\u0002 Kxxrishna\n";
            var revisionMap = WordSelection.VisibleMap.Create(revised, 100, 100 + revised.Length, new[] { 103 }, new[] { 105 });
            var revisedSnapshot = new WordSelection.NoteSnapshot(Session(document, 111), revisionMap);
            try
            {
                check(revisedSnapshot.PlanCaret(false, false) && revisedSnapshot.Text == "Krishna" && revisedSnapshot.Start == 102 && revisedSnapshot.End == 111, "Track Changes projection retains native rather than visible word endpoints");
                check(revisionMap.VisibleOffset(104) == 3 && revisionMap.VisibleOffset(111) == 9 && revisionMap.VisibleOffset(99) == -1, "Native caret offsets map through deleted text and reject out-of-range positions");
            }
            finally
            {
                revisedSnapshot.Release();
            }

            int[][] bounds =
            {
                new[]
                {
                    100,
                    120
                },
                new[]
                {
                    121,
                    150
                },
                new[]
                {
                    151,
                    175
                }
            };
            check(WordSelection.FindNote(3, 130, 140, index => bounds[index - 1]) == 2, "A native range identifies its individual note");
            check(WordSelection.FindNote(3, 119, 130, index => bounds[index - 1]) == 0, "Cross-note selections are refused even with custom reference symbols");
            check(WordSelection.FindNote(3, 120, 120, index => bounds[index - 1]) == 0, "A reference-mark gap cannot inherit the preceding note");
            check(!WordSelection.WithinNote(150, 150, 121, 150) && !WordSelection.WithinNote(120, 120, 121, 150), "Caret restoration cannot cross the current note boundary");
            check(WordSelection.NoteTail("deleted ", " ", " "), "Hidden ordinary deletion history can preserve the same visible tail");
            check(!WordSelection.NoteTail("\u0013field\u0015 ", " ", " ") && !WordSelection.NoteTail("!", "!", " "), "Caret restoration refuses structural marks and changed trailing punctuation");
            int reads = 0;
            check(WordSelection.FindNote(1000000, 1234567, 1234568, index =>
            {
                reads++;
                return new[]
                {
                    (index - 1) * 100,
                    (index - 1) * 100 + 90
                };
            }) == 12346 && reads <= 21, "Note lookup reads bounded metadata rather than enumerating note text");
            foreach (bool clippedLeft in new[]
            {
                true,
                false
            }

            )
            {
                string fragment = clippedLeft ? "Krishna " : " Krishna";
                var clipped = WordSelection.VisibleMap.Create(fragment, 110, 110 + fragment.Length, new int[0], new int[0]);
                var target = new WordSelection.NoteSnapshot(Session(document, 114), clipped);
                try
                {
                    check(!target.PlanCaret(false, false), "A clipped context edge cannot supply a complete-word proof");
                }
                finally
                {
                    target.Release();
                }
            }

            const string trailing = "\u0002 KrishnaXX next\n";
            var trailingMap = WordSelection.VisibleMap.Create(trailing, 100, 100 + trailing.Length, new[] { 109 }, new[] { 111 });
            var beforeDeletion = new WordSelection.NoteSnapshot(Session(document, 109), trailingMap);
            try
            {
                check(beforeDeletion.PlanBehind("Krishna", false, false, false) && beforeDeletion.End == 109, "A behind-caret target stops at the actual caret instead of absorbing a following deletion");
                check(beforeDeletion.PlanCaret(true, false) && beforeDeletion.Start == 108 && beforeDeletion.End == 109, "Letter discovery cannot select hidden history past the caret");
            }
            finally
            {
                beforeDeletion.Release();
            }

            var selectedSession = Session(document, 102);
            selectedSession.B = 111;
            var selectedResult = new WordSelection.NoteSnapshot(selectedSession, trailingMap);
            try
            {
                check(selectedResult.Target(2, 9, 102, 111) && selectedResult.PlanResult("Krishna", 102, "") && selectedResult.End == 111, "Result recovery preserves the exact selected native range around hidden trailing deletions");
            }
            finally
            {
                selectedResult.Release();
            }

            var transaction = new BoundRange
            {
                Document = document,
                StoryType = 2,
                Start = 102,
                End = 109
            };
            int proofs = 0;
            Func<object, int, int, int, bool> proof = (owner, story, a, b) =>
            {
                proofs++;
                return object.ReferenceEquals(owner, document) && story == 2 && a == 102 && b == 109;
            };
            check(WordSelection.VerifyNoteRange(document, transaction, 2, 102, 109, proof) && proofs == 1, "Replacement proof is tied to the transaction's bound range");
            transaction.Document = new object ();
            proofs = 0;
            check(!WordSelection.VerifyNoteRange(document, transaction, 2, 102, 109, proof) && proofs == 0, "A bound range from another document is refused before consulting fresh selection");
            transaction.Document = document;
            transaction.Start = 103;
            check(!WordSelection.VerifyNoteRange(document, transaction, 2, 102, 109, proof) && proofs == 0, "Matching text at another native position cannot reuse a transaction");
            transaction.Start = 102;
            check(!WordSelection.VerifyNoteRange(document, transaction, 2, 102, 109, (owner, story, a, b) =>
            {
                transaction.End++;
                return true;
            }), "A range changed during the fresh selection check is refused");
            transaction.End = 109;
            check(!WordSelection.VerifyNoteRange(document, transaction, 2, 102, 109, (owner, story, a, b) =>
            {
                transaction.Document = new object ();
                return true;
            }), "Document identity is checked after the callback as well as before it");
            transaction.Document = document;
            check(!WordSelection.VerifyNoteRange(document, transaction, 2, 102, 109, (owner, story, a, b) =>
            {
                throw new InvalidOperationException("disconnected");
            }), "Provider failures grant no replacement permission");
            return passed;
        }
    }
}
