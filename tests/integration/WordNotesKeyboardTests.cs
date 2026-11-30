// Interactive driver for real registered hotkeys delivered by Computer Use.
// This runner only prepares/observes its own Word fixture; it never synthesizes
// conversion, undo or WM_HOTKEY messages. One private resident replaces the
// ordinary resident temporarily, and the ordinary executable is restored.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

namespace KeyJaya
{
    public static class WordNotesKeyboardEntry
    {
        [STAThread]
        public static int Main(string[] args)
        {
            return WordNotesLiveTests.KeyboardMain(args);
        }
    }

    public static partial class WordNotesLiveTests
    {
        sealed class KeyboardClipboardMonitor : IDisposable
        {
            readonly object gate = new object ();
            readonly ManualResetEvent stop = new ManualResetEvent(false);
            readonly Thread worker;
            readonly string path;
            uint last;
            IntPtr lastOwner;
            bool first = true;
            internal string Failure;
            internal volatile string Phase = "setup";
            internal KeyboardClipboardMonitor(string run)
            {
                path = Path.Combine(run, "clipboard-sequence.jsonl");
                Sample();
                worker = new Thread(() =>
                {
                    try
                    {
                        while (!stop.WaitOne(10))
                            Sample();
                    }
                    catch (Exception ex)
                    {
                        Failure = ex.GetType().Name;
                    }
                })
                {
                    IsBackground = true
                };
                worker.Start();
            }

            internal void Sample()
            {
                lock (gate)
                {
                    uint sequence = Native.GetClipboardSequenceNumber(), after, pid;
                    IntPtr owner = Native.ClipboardOwner();
                    Native.GetWindowThreadProcessId(owner, out pid);
                    after = Native.GetClipboardSequenceNumber();
                    bool stable = after == sequence && owner == Native.ClipboardOwner();
                    if (!first && stable && sequence == last && owner == lastOwner)
                        return;
                    string process = null;
                    try
                    {
                        if (pid != 0)
                            using (var observed = Process.GetProcessById((int)pid))
                                process = observed.ProcessName;
                    }
                    catch (Exception)
                    {
                        process = "unavailable";
                    }

                    File.AppendAllText(path, new JavaScriptSerializer().Serialize(new { utc = DateTime.UtcNow.ToString("o"), phase = Phase, sequence = sequence, sequence_after = after, stable = stable, owner = owner.ToInt64(), owner_pid = pid, owner_process = process }) + Environment.NewLine);
                    first = false;
                    last = sequence;
                    lastOwner = owner;
                }
            }

            public void Dispose()
            {
                stop.Set();
                if (!worker.Join(2000))
                    Failure = "clipboard monitor shutdown timed out";
                else
                    stop.Dispose();
            }
        }

        [DllImport("kernel32.dll", SetLastError = true)]
        static extern IntPtr OpenThread(uint access, bool inherit, uint id);
        [DllImport("kernel32.dll")]
        static extern uint SuspendThread(IntPtr thread);
        [DllImport("kernel32.dll")]
        static extern uint ResumeThread(IntPtr thread);
        [DllImport("kernel32.dll")]
        static extern bool CloseHandle(IntPtr handle);
        static void ArmRegisteredKey(IntPtr resident, int candidatePid, string profile)
        {
            // Automation keys intentionally keep LLKHF_INJECTED. Their releases
            // invalidate the resident generation, so dispatch only after that
            // input has drained. Hold just this owned candidate's UI queue;
            // its input-hook thread and Word remain responsive and unchanged.
            Check(ResidentWindow(profile, candidatePid) == resident, "queue gate targets the private candidate only");
            uint pid;
            uint thread = Native.GetWindowThreadProcessId(resident, out pid);
            Check(pid == candidatePid, "queue gate thread belongs to the private resident");
            IntPtr handle = OpenThread(2, false, thread);
            Check(handle != IntPtr.Zero, "open only the private UI thread for bounded scheduling");
            uint prior = SuspendThread(handle);
            if (prior != 0)
            {
                if (prior != uint.MaxValue)
                    ResumeThread(handle);
                CloseHandle(handle);
                Check(false, "private UI queue was not already suspended");
            }

            try
            {
                new Thread(() =>
                {
                    Thread.Sleep(5000);
                    ResumeThread(handle);
                    CloseHandle(handle);
                })
                {
                    IsBackground = true
                }.Start();
            }
            catch (Exception)
            {
                ResumeThread(handle);
                CloseHandle(handle);
                throw;
            }
        }

        sealed class KeyCase
        {
            public int index, view, story;
            public string role, input, output, key;
            public bool tracking;
            public string Label
            {
                get
                {
                    return (view == 1 ? "Draft" : "Outline") + "/" + (story == 2 ? "footnote" : "endnote") + "/" + role + "/tracking=" + tracking;
                }
            }
        }

        sealed class KeyCommand
        {
            public int id { get; set; }
            public string action { get; set; }
        }

        sealed class KeyboardPreparation
        {
            public string candidate_sha256 { get; set; }
            public bool use_queue_gate { get; set; }
            public string[] roles { get; set; }
        }

        static readonly JavaScriptSerializer keyJson = new JavaScriptSerializer();
        static IntPtr ResidentWindow(string profile, int expectedPid)
        {
            var find = typeof(LaunchRequests).GetMethod("FindWindow", BindingFlags.Static | BindingFlags.NonPublic);
            IntPtr window = (IntPtr)find.Invoke(null, new object[] { null, LaunchRequests.Caption(profile) });
            uint actual;
            Native.GetWindowThreadProcessId(window, out actual);
            return actual == expectedPid ? window : IntPtr.Zero;
        }

        static string Hash(string path)
        {
            using (var input = File.OpenRead(path))
            using (var sha = SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(input)).Replace("-", "");
        }

        static Dictionary<string, string> InstalledState(string root)
        {
            var result = new Dictionary<string, string>();
            foreach (string folder in new[]
            {
                "config",
                "state"
            }

            )
            {
                string directory = Path.Combine(root, folder);
                if (Directory.Exists(directory))
                    foreach (string path in Directory.GetFiles(directory, "*", SearchOption.AllDirectories))
                        result.Add(path.Substring(root.Length + 1), Hash(path));
            }

            return result;
        }

        static bool CloseResident(Process process, string root)
        {
            if (process.HasExited)
                return true;
            IntPtr window = ResidentWindow(root, process.Id);
            if (window == IntPtr.Zero || !Native.PostMessage(window, 0x10, IntPtr.Zero, IntPtr.Zero))
                return false;
            return process.WaitForExit(8000);
        }

        static List<KeyCase> KeyPlan()
        {
            var plan = new List<KeyCase>();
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
                    foreach (string role in new[]
                    {
                        "unicode",
                        "balaram",
                        "plain",
                        "itrans",
                        "devanagari",
                        "bengali",
                        "letter",
                        "unicode-tracked"
                    }

                    )
                        plan.Add(new KeyCase { index = plan.Count, view = view, story = story, role = role, tracking = role == "unicode-tracked", input = role.StartsWith("unicode", StringComparison.Ordinal) ? "Krishna" : role == "letter" ? "a" : "kṛṣṇa", output = role.StartsWith("unicode", StringComparison.Ordinal) ? "Kṛṣṇa" : role == "letter" ? "ā" : role == "balaram" ? EncodingMap.Balaram("kṛṣṇa") : role == "plain" ? "krsna" : role == "itrans" ? Itrans.Encode("kṛṣṇa") : IndicScripts.FromIast("kṛṣṇa", role), key = role.StartsWith("unicode", StringComparison.Ordinal) ? "Control_L+period" : role == "balaram" ? "Control_L+comma" : role == "plain" ? "Control_L+slash" : role == "itrans" ? "Control_L+backslash" : role == "devanagari" ? "Control_L+bracketleft" : role == "bengali" ? "Control_L+bracketright" : "grave" });
            return plan;
        }

        static void WriteKeyResponse(string path, object response)
        {
            string temp = path + ".tmp";
            File.WriteAllText(temp, keyJson.Serialize(response), new UTF8Encoding(false));
            File.Move(temp, path);
        }

        public static int KeyboardMain(string[] args)
        {
            if (args.Length != 5 && args.Length != 6 || args[0] != "--keyboard-desktop")
                return 2;
            string root = Path.GetFullPath(args[1]), run = Path.GetFullPath(args[2]);
            string installedExe = Path.GetFullPath(args[4]);
            if (!run.StartsWith(Path.Combine(root, "out", "word-notes-keyboard") + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase) || !Directory.Exists(run))
                return 2;
            string profile = Path.Combine(run, "profile");
            scratch = Path.Combine(run, "scratch");
            if (Directory.Exists(scratch) || !Directory.Exists(Path.Combine(profile, "data")))
                return 2;
            Directory.CreateDirectory(scratch);
            string commands = Path.Combine(run, "commands"), responses = Path.Combine(run, "responses");
            Directory.CreateDirectory(commands);
            Directory.CreateDirectory(responses);
            string installedRoot = Directory.GetParent(Path.GetDirectoryName(installedExe)).FullName;
            string candidateExe = Path.Combine(root, "out", "app", "engine", "keyjaya-app.exe");
            object app = null, documents = null, document = null, window = null;
            var notes = new List<object>();
            Process originalResident = null, candidate = null;
            bool originalClosed = false, ownWord = false, candidateClosed = true;
            int restoredPid = 0;
            uint wordPid = 0, clipboard = Native.GetClipboardSequenceNumber();
            var clipboardMonitor = new KeyboardClipboardMonitor(run);
            string status = "failed", error = null;
            int from = args.Length == 6 ? int.Parse(args[5]) : 0;
            if (from < 0 || from >= 32)
                return 2;
            var preparation = keyJson.Deserialize<KeyboardPreparation>(File.ReadAllText(Path.Combine(run, "preparation.json")));
            var plan = KeyPlan().Where(item => item.index >= from && (preparation.roles == null || preparation.roles.Length == 0 || preparation.roles.Contains(item.role))).ToList();
            if (plan.Count == 0)
                return 2;
            Dictionary<string, string> installedBefore = null;
            try
            {
                current = "keyboard setup";
                Check(Hash(installedExe) == "0B354C443661FCEC7D12293C07B9FB268E64F09F9426362C5FD8A1290503588C", "installed executable has its recorded identity");
                Check(Hash(candidateExe) == preparation.candidate_sha256, "candidate matches the frozen app-only build recorded by preparation");
                installedBefore = InstalledState(installedRoot);
                File.WriteAllText(Path.Combine(run, "installed-state-before.json"), keyJson.Serialize(installedBefore));
                originalResident = Process.GetProcessById(int.Parse(args[3]));
                Check(string.Equals(originalResident.MainModule.FileName, installedExe, StringComparison.OrdinalIgnoreCase), "original resident PID and executable agree");
                Check(CloseResident(originalResident, installedRoot), "original resident exits gracefully before a test resident starts");
                originalClosed = true;
                candidate = Process.Start(new ProcessStartInfo(candidateExe, "--root \"" + profile + "\" --diagnostic") { UseShellExecute = false, CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden });
                candidateClosed = false;
                DateTime deadline = DateTime.UtcNow.AddMinutes(12);
                IntPtr resident = IntPtr.Zero;
                for (int n = 0; n < 160 && resident == IntPtr.Zero && !candidate.HasExited; n++)
                {
                    resident = ResidentWindow(profile, candidate.Id);
                    Thread.Sleep(50);
                }

                Check(resident != IntPtr.Zero && !candidate.HasExited, "private diagnostic resident is running");
                Thread.Sleep(500);
                string log = Path.Combine(profile, "logs", "keyjaya.log");
                Check(!File.Exists(log) || !File.ReadAllText(log).Contains("shortcut unavailable"), "all private profile shortcuts register successfully");
                int[] existing = Process.GetProcessesByName("WINWORD").Select(p => p.Id).ToArray();
                app = Activator.CreateInstance(Type.GetTypeFromProgID("Word.Application", true));
                documents = Get(app, "Documents");
                Check(Convert.ToInt32(Get(documents, "Count")) == 0, "fresh Word application has no working documents");
                document = Call(documents, "Add");
                window = Get(document, "ActiveWindow");
                IntPtr owner = new IntPtr(Convert.ToInt64(Get(window, "Hwnd")));
                Native.GetWindowThreadProcessId(owner, out wordPid);
                Check(wordPid != 0 && !existing.Contains((int)wordPid), "keyboard fixture exclusively owns its new Word process");
                ownWord = true;
                Set(app, "DisplayAlerts", 0);
                Set(document, "TrackRevisions", false);
                object content = Get(document, "Content");
                try
                {
                    Set(content, "Text", "Disposable KeyJaya keyboard notes fixture. Body and neighboring notes stay unchanged.");
                }
                finally
                {
                    Free(content);
                }

                notes.Add(AddNote(document, "Footnotes", 12, "initial target"));
                notes.Add(AddNote(document, "Footnotes", 24, "Untouched footnote neighbor."));
                notes.Add(AddNote(document, "Endnotes", 36, "initial target"));
                notes.Add(AddNote(document, "Endnotes", 48, "Untouched endnote neighbor."));
                Call(document, "SaveAs2", Path.Combine(scratch, "disposable-keyboard-notes.docx"));
                Set(app, "Visible", true);
                Call(app, "Activate");
                Native.SetForegroundWindow(owner);
                File.WriteAllText(Path.Combine(run, "ready.json"), keyJson.Serialize(new { hwnd = owner.ToInt64(), word_pid = wordPid, resident_pid = candidate.Id, profile = profile, deadline_utc = deadline.ToString("o"), cases = plan }));
                int next = 0, lastCommand = 0;
                string phase = "undone";
                bool armed = false;
                KeyCase active = null;
                string[] original = null, originalFonts = null;
                while (DateTime.UtcNow < deadline)
                {
                    string commandPath = Path.Combine(commands, (lastCommand + 1).ToString("D4") + ".json");
                    if (!File.Exists(commandPath))
                    {
                        Thread.Sleep(30);
                        continue;
                    }

                    var command = keyJson.Deserialize<KeyCommand>(File.ReadAllText(commandPath));
                    Check(command.id == lastCommand + 1, "commands are sequenced exactly once");
                    string responsePath = Path.Combine(responses, command.id.ToString("D4") + ".json");
                    lastCommand = command.id;
                    clipboardMonitor.Phase = "before " + command.action;
                    clipboardMonitor.Sample();
                    try
                    {
                        Check(!candidate.HasExited && ResidentWindow(profile, candidate.Id) == resident, "same private resident retains its verified identity");
                        if (command.action == "finish")
                        {
                            Check(next == plan.Count && phase == "undone" && samples.Count == plan.Count, "complete registered shortcut matrix has no missing cases");
                            string diagnosticLog = File.ReadAllText(log);
                            Check(diagnosticLog.Contains("clipboard mutation diagnostics active"), "private candidate has explicit clipboard mutation diagnostics");
                            Check(!diagnosticLog.Contains("mutation attempt operation="), "native note shortcuts never attempt a clipboard mutation");
                            Check(clipboardMonitor.Failure == null, "continuous clipboard metadata monitor is healthy");
                            Check(Native.GetClipboardSequenceNumber() == clipboard, "keyboard tests do not change clipboard data");
                            status = "passed";
                            WriteKeyResponse(responsePath, new { status = "passed", completed = samples.Count, checks = checks });
                            break;
                        }

                        Check(Native.GetForegroundWindow() == owner, "owned Word remains foreground before each command");
                        if (command.action == "prepare")
                        {
                            Check(phase == "undone" && next < plan.Count, "new cases start only after a verified keyboard undo");
                            active = plan[next++];
                            current = active.Label;
                            object note = notes[active.story == 2 ? 0 : 2];
                            Seed(app, document, note, active.input, false);
                            Pane(window, active.view, active.story);
                            object range = NoteRange(note, active.role == "letter" ? 8 + active.input.Length : 8, active.role == "letter" ? 0 : active.input.Length);
                            try
                            {
                                Call(range, "Select");
                            }
                            finally
                            {
                                Free(range);
                            }

                            Thread.Sleep(100);
                            Check(WordPasteOptions.DocumentFocused(owner), "fixture publishes focused native note text");
                            original = Oracle(document);
                            originalFonts = Fonts(note, original[active.story == 2 ? 1 : 3].Length);
                            Check(original[active.story == 2 ? 1 : 3] == "Before. " + active.input + " After.", "fixture's independent XML seed is exact");
                            Set(document, "TrackRevisions", active.tracking);
                            phase = "prepared";
                            armed = false;
                            WriteKeyResponse(responsePath, new { status = "ready", fixture = active, hwnd = owner.ToInt64(), focus = Native.FocusIdentity() });
                        }
                        else if (command.action == "arm")
                        {
                            if (DateTime.UtcNow.AddSeconds(25) >= deadline)
                                throw new TimeoutException("Verification deadline is too close; no key will be armed in this session.");
                            Check(phase == "prepared" && !armed, "each registered key is delivered once, with no retry");
                            if (preparation.use_queue_gate)
                                ArmRegisteredKey(resident, candidate.Id, profile);
                            armed = true;
                            WriteKeyResponse(responsePath, new { status = "armed", fixture = active, queue_gate_ms = preparation.use_queue_gate ? 5000 : 0, flags_unchanged = true });
                        }
                        else
                        {
                            bool converted = command.action == "verify-conversion";
                            Check(converted ? phase == "prepared" && armed : command.action == "verify-undo" && phase == "converted", "keyboard verification follows prepare/conversion/undo order");
                            int index = active.story == 2 ? 1 : 3;
                            string expected = "Before. " + (converted ? active.output : active.input) + " After.";
                            bool matched = false;
                            string[] actual = null;
                            var wait = Stopwatch.StartNew();
                            while (wait.ElapsedMilliseconds < 15000 && DateTime.UtcNow < deadline)
                            {
                                Check(Native.GetForegroundWindow() == owner, "keyboard conversion/undo never reclaims lost foreground");
                                actual = Oracle(document);
                                object[] probeArgs =
                                {
                                    resident,
                                    (uint)(0x8000 + 35),
                                    IntPtr.Zero,
                                    IntPtr.Zero,
                                    (uint)2,
                                    (uint)500,
                                    UIntPtr.Zero
                                };
                                bool idle = (IntPtr)typeof(LaunchRequests).GetMethod("SendMessageTimeout", BindingFlags.Static | BindingFlags.NonPublic).Invoke(null, probeArgs) != IntPtr.Zero && (UIntPtr)probeArgs[6] == UIntPtr.Zero;
                                if (actual[index] == expected && idle)
                                {
                                    matched = true;
                                    break;
                                }

                                Thread.Sleep(100);
                            }

                            if (!matched && DateTime.UtcNow >= deadline)
                                throw new TimeoutException("Verification deadline expired before this case finished; this case is incomplete.");
                            Check(matched, "actual keyboard " + (converted ? "conversion" : "undo") + " reaches its exact result; observed=" + keyJson.Serialize(actual));
                            for (int n = 0; n < original.Length; n++)
                                Check(actual[n] == (n == index ? expected : original[n]), "keyboard action preserves every other note and body story: " + n);
                            object target = notes[active.story == 2 ? 0 : 2];
                            if (converted)
                            {
                                Check(active.tracking ? Revisions(target) > 0 : Revisions(target) == 0, "keyboard conversion honors tracking state");
                                phase = "converted";
                            }
                            else
                            {
                                Check(Fonts(target, expected.Length).SequenceEqual(originalFonts), "keyboard undo restores all original note fonts");
                                Check(Revisions(target) == 0, "keyboard undo restores original revision state");
                                phase = "undone";
                                samples.Add(new { key = current, status = "passed", shortcut = active.key, undo = "Control_L+z", tracking = active.tracking });
                            }

                            WriteKeyResponse(responsePath, new { status = "passed", fixture = active, phase = phase, completed = samples.Count, checks = checks });
                        }
                    }
                    catch (Exception failure)
                    {
                        WriteKeyResponse(responsePath, new { status = "failed", error = failure.ToString(), current = current });
                        throw;
                    }
                    finally
                    {
                        clipboardMonitor.Phase = "after " + command.action;
                        clipboardMonitor.Sample();
                    }
                }

                if (status != "passed")
                    throw new TimeoutException("Bounded session expired before all requested cases finished.");
            }
            catch (Exception failure)
            {
                if (failure.GetBaseException() is TimeoutException)
                    status = "expired";
                error = failure.ToString();
                Console.WriteLine(error);
                if (ownWord && document != null)
                {
                    try
                    {
                        File.WriteAllText(Path.Combine(scratch, "failure-flat-opc.xml"), Convert.ToString(Get(document, "WordOpenXML")));
                    }
                    catch (Exception)
                    {
                    }
                }
            }
            finally
            {
                foreach (object note in notes)
                    Free(note);
                Free(window);
                Free(document);
                Free(documents);
                if (ownWord && app != null)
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
                if (candidate != null)
                {
                    try
                    {
                        candidateClosed = CloseResident(candidate, profile);
                    }
                    catch (Exception)
                    {
                        candidateClosed = false;
                    }
                }

                if (originalClosed && candidateClosed)
                {
                    try
                    {
                        var restored = Process.Start(new ProcessStartInfo(installedExe) { UseShellExecute = false, CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden });
                        restoredPid = restored.Id;
                    }
                    catch (Exception failure)
                    {
                        error = (error ?? "") + " Restore failed: " + failure;
                        status = "failed";
                    }
                }

                if (!candidateClosed)
                {
                    status = "failed";
                    error = (error ?? "") + " Private resident did not close; original was not started concurrently.";
                }

                var installedAfter = InstalledState(installedRoot);
                clipboardMonitor.Dispose();
                if (clipboardMonitor.Failure != null)
                {
                    status = "failed";
                    error = (error ?? "") + " Clipboard monitor failed: " + clipboardMonitor.Failure;
                }

                bool preserved = installedBefore != null && installedBefore.Count == installedAfter.Count && installedBefore.All(pair => installedAfter.ContainsKey(pair.Key) && installedAfter[pair.Key] == pair.Value);
                if (!preserved)
                {
                    status = "failed";
                    error = (error ?? "") + " Installed config/state fingerprints changed.";
                }

                File.WriteAllText(Path.Combine(run, "results.json"), keyJson.Serialize(new { status = status, error = error, checks = checks, samples = samples, queue_gate_ms = preparation.use_queue_gate ? 5000 : 0, clipboard_sequence_before = clipboard, clipboard_sequence_after = Native.GetClipboardSequenceNumber(), word_pid = wordPid, original_resident_pid = args[3], restored_resident_pid = restoredPid, private_resident_closed = candidateClosed, installed_state_unchanged = preserved, installed_executable_sha256 = Hash(installedExe), candidate_sha256 = Hash(candidateExe) }));
                if (candidate != null)
                    candidate.Dispose();
                if (originalResident != null)
                    originalResident.Dispose();
            }

            return status == "passed" ? 0 : 1;
        }
    }
}
