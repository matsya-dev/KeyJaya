// Deterministic key-release ownership and input-hold contracts. No hooks, desktop
// automation, clipboard data, resident startup or timing sleeps are involved.
using System;

namespace KeyJaya
{
    internal static class RegisteredShortcutTests
    {
        static int checks;
        static void Check(bool value, string message)
        {
            if (!value)
                throw new Exception("Registered shortcut: " + message);
            checks++;
        }

        static readonly IntPtr owner = new IntPtr(42);
        static int[] Focus()
        {
            return new[]
            {
                42,
                0,
                123,
                456,
                789,
                0
            };
        }

        static readonly DateTime now = new DateTime(2026, 11, 16, 0, 0, 0, DateTimeKind.Utc);
        static bool Release(RegisteredShortcutReleases gate, uint key, uint flags = 0x90, int message = 0x101, int[] focus = null, int milliseconds = 20, bool paused = false, uint scan = 0, long holdGeneration = 1)
        {
            uint released;
            return gate.Consume(key, scan, flags, message, owner, focus ?? Focus(), paused, now.AddMilliseconds(milliseconds), holdGeneration, out released);
        }

        public static int Run()
        {
            checks = 0;
            foreach (bool controlFirst in new[]
            {
                false,
                true
            }

            )
                foreach (string shortcut in new[]
                {
                    "Ctrl+.",
                    "Ctrl+,",
                    "Ctrl+/",
                    "Ctrl+\\",
                    "Ctrl+[",
                    "Ctrl+]"
                }

                )
                {
                    var binding = new ShortcutBinding(shortcut, false);
                    var gate = new RegisteredShortcutReleases();
                    var state = new InputState();
                    state.Clear(); // initiating generated key-down, before WM_HOTKEY
                    gate.Begin(owner, Focus(), binding, now, 1);
                    long stamp = state.Generation;
                    uint first = controlFirst ? 0xA2u : binding.Key, last = controlFirst ? binding.Key : 0xA2u;
                    if (!Release(gate, first))
                        state.Clear();
                    if (!Release(gate, last))
                        state.Clear();
                    Check(state.Generation == stamp, "either initiating release order retains the asynchronous request: " + shortcut);
                    Check(!Release(gate, binding.Key), "duplicate trigger release is not exempted");
                }

            var releases = new RegisteredShortcutReleases();
            uint canonical;
            releases.Begin(owner, Focus(), new ShortcutBinding("Ctrl+Alt+Shift+K", false), now, 1);
            Check(releases.Consume(0x11, 0, 0x91, 0x101, owner, Focus(), false, now, 1, out canonical) && canonical == 0xA3, "generic extended Ctrl release identifies its actual side");
            Check(releases.Consume(0x12, 0, 0x91, 0x105, owner, Focus(), false, now, 1, out canonical) && canonical == 0xA5, "system-key Alt release uses the registered modifier category");
            Check(releases.Consume(0x10, 0x36, 0x90, 0x101, owner, Focus(), false, now, 1, out canonical) && canonical == 0xA1, "generic right Shift uses its scan code");
            Check(Release(releases, 0x4B), "custom registered trigger release is recognized");
            foreach (string failure in new[]
            {
                "keydown",
                "physical",
                "lower-integrity",
                "wrong-key",
                "wrong-modifier",
                "wrong-focus",
                "paused",
                "expired",
                "clock-reversed",
                "wrong-message",
                "wrong-window"
            }

            )
            {
                releases.Begin(owner, Focus(), new ShortcutBinding("Ctrl+.", false), now, 1);
                int[] changed = Focus();
                changed[4]++;
                bool accepted = failure == "wrong-window" ? releases.Consume(0xBE, 0, 0x90, 0x101, new IntPtr(43), Focus(), false, now, 1, out canonical) : Release(releases, failure == "wrong-key" ? 0x41u : failure == "wrong-modifier" ? 0xA0u : 0xBEu, failure == "keydown" ? 0x10u : failure == "physical" ? 0x80u : failure == "lower-integrity" ? 0x92u : 0x90u, failure == "keydown" ? 0x100 : failure == "wrong-message" ? 0x100 : 0x101, failure == "wrong-focus" ? changed : null, failure == "expired" ? 601 : failure == "clock-reversed" ? -1 : 20, failure == "paused");
                Check(!accepted && !Release(releases, 0xBE), "unrelated/unsafe input cancels the exception: " + failure);
            }

            releases.Begin(owner, Focus(), new ShortcutBinding("`", true), now, 1);
            Check(Release(releases, 0xC0), "registered backtick release does not cancel its letter conversion");
            releases.Begin(owner, Focus(), new ShortcutBinding("`", true), now, 1);
            releases.Clear();
            Check(!Release(releases, 0xC0), "ordinary input reset retires release ownership");
            var originalFocus = Focus();
            releases.Begin(owner, originalFocus, new ShortcutBinding("Ctrl+.", false), now, 1);
            originalFocus[4]++;
            Check(Release(releases, 0xBE), "captured focus identity is not aliased to mutable caller data");
            foreach (bool invalidWindow in new[]
            {
                false,
                true
            }

            )
            {
                releases.Begin(invalidWindow ? IntPtr.Zero : owner, invalidWindow ? Focus() : null, new ShortcutBinding("Ctrl+.", false), now, 1);
                Check(!Release(releases, 0xBE), "missing native identity cannot authorize an exemption");
            }

            releases.Begin(owner, Focus(), new ShortcutBinding("Left Ctrl", true), now, 1);
            Check(!Release(releases, 0xA2), "modifier taps never acquire registered-shortcut release ownership");
            releases.Begin(owner, Focus(), new ShortcutBinding("Ctrl+.", false), now, 1);
            releases.Begin(owner, Focus(), new ShortcutBinding("Ctrl+,", false), now, 1);
            Check(!Release(releases, 0xBE) && !Release(releases, 0xBC), "a superseded trigger cannot finish or preserve a newer request");
            var hold = new Native.CorrectionInputHold();
            Check(hold.Begin(owner), "input hold begins without desktop access");
            hold.InitialRelease(0xA2);
            hold.InitialReleaseCompleted(0xA2, hold.Generation);
            Check(hold.Keyboard(new Native.KeyData { vk = 0xA2 }, 0x100, owner), "later physical Ctrl-down remains queued after the initiating generated release");
            Check(hold.Keyboard(new Native.KeyData { vk = 0xA2, flags = 0x80 }, 0x101, owner) && hold.Count == 2, "later physical Ctrl-up stays paired and ordered");
            hold.Take(owner);
            // A release may finish after its own hold retires, but it cannot
            // remove an initial release from a newer hold with the same HWND.
            Check(hold.Begin(owner), "first owned hold begins for lifetime checks");
            long previous = hold.Generation;
            releases.Begin(owner, Focus(), new ShortcutBinding("Ctrl+.", false), now, previous);
            Check(hold.FinishIfEmpty(owner), "empty hold can retire before its final initiating key-up");
            Check(Release(releases, 0xBE, holdGeneration: hold.Generation), "final release still belongs to the last retired hold");
            Check(!hold.InitialReleaseCompleted(0xA2, previous), "retired holds cannot mutate release bookkeeping");
            releases.Begin(owner, Focus(), new ShortcutBinding("Ctrl+.", false), now, previous);
            Check(hold.Begin(owner) && hold.Generation != previous, "new hold in the same window has a distinct identity");
            hold.InitialRelease(0xA2);
            Check(!Release(releases, 0xA2, holdGeneration: hold.Generation), "old release exemption cannot follow a replacement hold");
            Check(!hold.InitialReleaseCompleted(0xA2, previous), "stale completion cannot remove a newer hold's initiating release");
            Check(!hold.Keyboard(new Native.KeyData { vk = 0xA2 }, 0x100, owner) && hold.Count == 0, "new hold's initial Ctrl remains unqueued after stale completion refusal");
            Check(!hold.Keyboard(new Native.KeyData { vk = 0xA2, flags = 0x80 }, 0x101, owner), "new hold's initiating Ctrl-up still passes through");
            Check(hold.Keyboard(new Native.KeyData { vk = 0x41 }, 0x100, owner), "later typing stays queued for its original editor");
            int queued = hold.Count;
            Check(Resident.CanReuseManualInput(hold, owner, Focus(), Focus()), "same editor may continue its owned input hold");
            int[] otherPane = Focus();
            otherPane[4]++;
            Check(!Resident.CanReuseManualInput(hold, owner, Focus(), otherPane), "same Word window cannot retarget queued input into another pane");
            Check(!Resident.CanReuseManualInput(hold, new IntPtr(43), Focus(), Focus()) && hold.Count == queued && hold.Owns(owner), "refused reuse preserves queued input and its original owner");
            Check(!Resident.CanReuseManualInput(hold, owner, null, Focus()), "missing captured editor focus cannot authorize queue reuse");
            hold.Take(owner);
            foreach (int field in new[]
            {
                0,
                2,
                3,
                4
            }

            )
            {
                int[] partial = Focus();
                partial[field] = 0;
                releases.Begin(owner, partial, new ShortcutBinding("Ctrl+.", false), now, 1);
                Check(!Release(releases, 0xBE), "partial native identities never arm release ownership: " + field);
                releases.Begin(owner, Focus(), new ShortcutBinding("Ctrl+.", false), now, 1);
                Check(!Release(releases, 0xBE, focus: partial), "partial current identity invalidates release ownership: " + field);
            }

            releases.Begin(owner, Focus(), new ShortcutBinding("Ctrl+.", false), now, 0);
            Check(!Release(releases, 0xBE, holdGeneration: 0), "an unstarted hold has no release authority");
            Console.WriteLine("Registered shortcut releases: " + checks + " assertions; initiating releases, foreign input refusal, native focus, deadlines and FIFO.");
            return checks;
        }
    }
}
