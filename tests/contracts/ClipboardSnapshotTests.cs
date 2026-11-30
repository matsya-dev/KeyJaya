// Real disposable children and in-memory data objects; no system clipboard/OLE.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Threading;
using System.Windows.Forms;

namespace KeyJaya
{
    internal static class ClipboardSnapshotTests
    {
        static int checks;
        static void Check(bool value, string message)
        {
            if (!value)
                throw new Exception("Clipboard snapshot: " + message);
            checks++;
        }

        static DataObject Sample()
        {
            var data = new DataObject();
            data.SetData(DataFormats.UnicodeText, false, "Test \ud800 text कṛṣṇa\r\n");
            data.SetData("snapshot-bytes", false, new byte[] { 1, 0, 255 });
            data.SetData("HTML Format", false, new MemoryStream(new byte[] { 9, 8, 7 }));
            data.SetData(DataFormats.FileDrop, false, new[] { "first", "second" });
            return data;
        }

        internal static int Fixture(string mode)
        {
            if (mode == "exit")
                return 23;
            if (mode == "unsupported")
                return 1;
            if (mode == "empty-view")
                return 3;
            if (mode == "sequence-unavailable")
                return 9;
            if (mode == "stall")
            {
                Thread.Sleep(15000);
                return 0;
            }

            using (var output = Console.OpenStandardOutput())
            {
                if (mode == "bad")
                {
                    output.WriteByte(0);
                    return 0;
                }

                ClipboardSnapshot.Encode(output, new ClipboardSnapshot(Sample(), mode == "wrong" ? 42u : 41u));
            }

            if (mode == "complete-stall")
                Thread.Sleep(15000);
            return mode == "complete-exit" ? 23 : 0;
        }

        static Process Start(string mode)
        {
            return Process.Start(new ProcessStartInfo(Application.ExecutablePath, "--clipboard-fixture " + mode) { UseShellExecute = false, CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden, RedirectStandardInput = true, RedirectStandardOutput = true });
        }

        static bool Alive(int id)
        {
            try
            {
                using (var child = Process.GetProcessById(id))
                    return !child.HasExited;
            }
            catch (ArgumentException)
            {
                return false;
            }
        }

        static void Reject(byte[] bytes)
        {
            bool rejected = false;
            try
            {
                using (var input = new MemoryStream(bytes))
                    ClipboardSnapshot.Decode(input);
            }
            catch (Exception)
            {
                rejected = true;
            }

            Check(rejected, "malformed data is not a clipboard backup");
        }

        static void RecoveryPolicy()
        {
            long now = 0;
            var policy = new ClipboardCaptureFailures(() => now);
            string reason;
            bool report;
            var first = policy.Begin(41, out reason, out report);
            Check(first != null && first.Retry == 0, "first capture is immediate");
            Check(policy.Begin(42, out reason, out report) == null && report, "even a new sequence cannot overlap an active capture");
            policy.Finish(first, 41, false, true, "provider crash");
            Check(policy.Begin(41, out reason, out report) == null && report && reason.Contains("cooldown"), "provider crash starts a reported cooldown");
            Check(policy.Begin(41, out reason, out report) == null && !report, "repeated cooldown diagnostics are suppressed");
            now = 1999;
            Check(policy.Begin(41, out reason, out report) == null, "first retry cannot start early");
            now = 2000;
            var retry = policy.Begin(41, out reason, out report);
            Check(retry != null && retry.Retry == 1, "first recovery request becomes eligible after two seconds");
            Check(policy.Finish(first, 41, true, false, null) == null, "stale completion cannot reset a reserved retry");
            // A normal refusal/startup failure during recovery still consumes
            // that reserved retry; it cannot create unlimited helper launches.
            policy.Finish(retry, 41, false, false, "ordinary refusal");
            now = 11999;
            Check(policy.Begin(41, out reason, out report) == null, "second retry waits ten seconds after failed retry");
            now = 12000;
            retry = policy.Begin(41, out reason, out report);
            Check(retry != null && retry.Retry == 2, "second recovery attempt is bounded");
            policy.Finish(retry, 41, false, true, "timeout");
            now = 999999;
            Check(policy.Begin(41, out reason, out report) == null && report && reason.Contains("limit"), "time alone cannot bypass the recovery limit");
            Check(policy.Begin(41, out reason, out report) == null && !report, "limit diagnostics are not repeated on every key press");
            var fresh = policy.Begin(42, out reason, out report);
            Check(fresh != null && fresh.Retry == 0 && fresh.ResetBudget, "fresh clipboard data resets the budget");
            policy.Finish(fresh, 42, false, true, "crash");
            now += 2000;
            retry = policy.Begin(42, out reason, out report);
            Check(policy.Finish(retry, 42, true, false, null).Contains("recovered"), "validated recovery is reported");
            fresh = policy.Begin(42, out reason, out report);
            Check(fresh != null && fresh.Retry == 0, "successful recovery removes the cooldown");
            policy.Finish(fresh, 42, false, false, "unsupported");
            fresh = policy.Begin(42, out reason, out report);
            Check(fresh != null, "ordinary initial refusal remains retryable");
            Check(policy.Finish(fresh, 42, false, false, "unsupported") == null, "repeated ordinary refusal logs are deduplicated");
            fresh = policy.Begin(42, out reason, out report);
            policy.Finish(fresh, 43, false, true, "old provider crash");
            fresh = policy.Begin(43, out reason, out report);
            Check(fresh != null && fresh.Retry == 0, "failure of old clipboard data never poisons its replacement");
            policy.Finish(fresh, 43, true, false, null);
            first = policy.Begin(43, out reason, out report);
            policy.Finish(first, 0, false, true, "provider crash");
            Check(policy.Begin(0, out reason, out report) == null && reason.Contains("sequence unavailable"), "unknown sequence cannot authorize a capture");
            Check(policy.Begin(43, out reason, out report) == null && reason.Contains("cooldown"), "unknown sequence cannot reset the previous provider failure");
            now += 2000;
            retry = policy.Begin(43, out reason, out report);
            Check(retry != null && retry.Retry == 1, "known data keeps its recovery budget after an unknown observation");
            Check(policy.Finish(retry, 0, true, false, null) != null, "unknown sequence cannot report a successful recovery");
            now += 10000;
            retry = policy.Begin(43, out reason, out report);
            Check(retry != null && retry.Retry == 2, "unknown sequence during recovery still consumes the reserved retry");
            policy.Finish(retry, 43, true, false, null);
            first = policy.Begin(43, out reason, out report);
            policy.Finish(first, 44, false, true, "timeout", false);
            Check(policy.Begin(43, out reason, out report) == null && reason.Contains("shutdown unconfirmed"), "unconfirmed helper shutdown blocks another launch");
            Check(policy.Begin(44, out reason, out report) == null && reason.Contains("restart"), "fresh clipboard data cannot bypass an unconfirmed live helper");
        }

        static void CleanupContracts()
        {
            bool killed = false, disposed = false;
            var waits = new System.Collections.Generic.List<int>();
            bool stopped = ClipboardSnapshot.CloseHelper(() =>
            {
                throw new IOException("closed pipe");
            }, milliseconds =>
            {
                waits.Add(milliseconds);
                return killed;
            }, () => killed = true, () => disposed = true);
            Check(stopped && killed && disposed && waits.SequenceEqual(new[] { 100, 250 }), "closing a broken input pipe cannot skip owned-helper termination or disposal");
            killed = disposed = false;
            waits.Clear();
            stopped = ClipboardSnapshot.CloseHelper(() =>
            {
            }, milliseconds =>
            {
                waits.Add(milliseconds);
                throw new IOException("wait failed");
            }, () =>
            {
                killed = true;
                throw new IOException("kill failed");
            }, () =>
            {
                disposed = true;
                throw new IOException("dispose failed");
            });
            Check(!stopped && killed && disposed && waits.SequenceEqual(new[] { 100, 250 }), "shutdown exceptions cannot masquerade as confirmed exit or skip later cleanup steps");
            killed = false;
            Check(ClipboardSnapshot.CloseHelper(() =>
            {
            }, milliseconds => true, () => killed = true, () =>
            {
            }) && !killed, "an exited owned helper is never killed again");
        }

        static void UnavailableContracts()
        {
            long now = 0;
            var policy = new ClipboardCaptureFailures(() => now);
            int attempts = 0;
            Func<Process> start = () =>
            {
                attempts++;
                return Start("good");
            };
            Check(ClipboardSnapshot.Capture(start, () => 0u, 2500, policy) == null && attempts == 0, "unknown initial sequence never launches a helper");
            Check(ClipboardSnapshot.Capture(start, () =>
            {
                throw new IOException("unavailable sequence");
            }, 2500, policy) == null && attempts == 0, "sequence reader exceptions fail closed without launching a helper");
            Check(ClipboardSnapshot.Capture(start, () => 41u, 2500, policy, value => ClipboardSnapshot.Verification.Unavailable) == null, "temporary native-reader unavailability cannot authorize capture");
            Check(ClipboardSnapshot.LastFailure == "native Unicode snapshot verification unavailable", "busy native verification is diagnosed separately from a provider mismatch");
            Check(ClipboardSnapshot.Capture(start, () => 41u, 2500, policy) != null && attempts == 2, "busy native verification does not quarantine healthy clipboard data");
            int reads = 0;
            Check(ClipboardSnapshot.Capture(start, () => ++reads >= 4 ? 0u : 41u, 2500, policy) == null, "unknown final sequence cannot return a previously validated snapshot");
            Check(ClipboardSnapshot.LastFailure == "clipboard sequence unavailable", "unknown final sequence is diagnosed without claiming a clipboard replacement");
            Check(ClipboardSnapshot.Capture(start, () => 41u, 2500, policy) != null, "unknown final observation releases its reservation without inventing a new sequence");
            reads = 0;
            Check(ClipboardSnapshot.Capture(() => Start("exit"), () =>
            {
                if (++reads > 1)
                    throw new IOException("lost sequence after provider death");
                return 41u;
            }, 2500, policy) == null, "sequence-reader failure during cleanup cannot escape or strand the reservation");
            int before = attempts;
            Check(ClipboardSnapshot.Capture(start, () => 41u, 2500, policy) == null && attempts == before, "unknown cleanup observation retains the failed-provider cooldown");
            now = 2000;
            Check(ClipboardSnapshot.Capture(start, () => 41u, 2500, policy, value => ClipboardSnapshot.Verification.Unavailable) == null, "busy native verification still refuses a reserved recovery attempt");
            before = attempts;
            Check(ClipboardSnapshot.Capture(start, () => 41u, 2500, policy) == null && attempts == before, "busy recovery cannot reset the existing provider-failure cooldown");
            now = 12000;
            Check(ClipboardSnapshot.Capture(start, () => 41u, 2500, policy) != null, "a later fully validated retry can recover after temporary native contention");
            bool read = false, rejected = false;
            try
            {
                ClipboardSnapshot.ReadText(() => 0u, delegate (uint sequence, int limit, out string text)
                {
                    read = true;
                    text = "";
                    return true;
                }, () => null);
            }
            catch (System.Runtime.InteropServices.ExternalException)
            {
                rejected = true;
            }

            Check(rejected && !read, "an unknown sequence cannot become readable empty text for clipboard cycling");
            rejected = false;
            try
            {
                ClipboardSnapshot.ReadSource(() =>
                {
                    read = true;
                    return Sample();
                }, () => 0u, 0u, () => true, format => false, milliseconds =>
                {
                });
            }
            catch (ClipboardSnapshot.Refused error)
            {
                rejected = error.Code == 9;
            }

            Check(rejected && !read, "helper refuses an unknown sequence before invoking any clipboard provider");
        }

        public static int Run()
        {
            checks = 0;
            RecoveryPolicy();
            CleanupContracts();
            UnavailableContracts();
            uint textSequence = 41;
            string textFailure = null;
            ClipboardSnapshot.UnicodeReader textReader = delegate (uint seq, int bound, out string text)
            {
                text = "";
                return textFailure == null;
            };
            Check(ClipboardSnapshot.ReadText(() => textSequence, textReader, () => textFailure) == "", "readable empty Unicode remains available");
            textFailure = "Unicode payload unavailable";
            Check(ClipboardSnapshot.ReadText(() => textSequence, textReader, () => textFailure) == null, "nontext clipboard is distinct from provider failure");
            textFailure = "clipboard busy";
            bool textRefused = false;
            try
            {
                ClipboardSnapshot.ReadText(() => textSequence, textReader, () => textFailure);
            }
            catch (System.Runtime.InteropServices.ExternalException)
            {
                textRefused = true;
            }

            Check(textRefused, "failed native read never masquerades as readable empty data");
            textRefused = false;
            try
            {
                ClipboardSnapshot.ReadText(() => textSequence, delegate (uint seq, int bound, out string text)
                {
                    textSequence++;
                    text = "older";
                    return true;
                }, () => null);
            }
            catch (System.Runtime.InteropServices.ExternalException)
            {
                textRefused = true;
            }

            Check(textRefused, "a newer clipboard invalidates native text too");
            int sourceReads = 0, waits = 0;
            var readySource = Sample();
            var delayedSource = ClipboardSnapshot.ReadSource(() => ++sourceReads < 3 ? new DataObject() : readySource, () => 41u, 41, () => false, format => false, milliseconds =>
            {
                Check(milliseconds == 20, "clipboard view retry has a short fixed delay");
                waits++;
            });
            Check(sourceReads == 3 && waits == 2 && delayedSource.GetFormats(false).Length == 4, "a transient empty OLE view is retried without discarding any native clipboard data");
            int refusalCode = 0;
            sourceReads = waits = 0;
            try
            {
                ClipboardSnapshot.ReadSource(() =>
                {
                    sourceReads++;
                    return null;
                }, () => 41u, 41, () => false, format => false, milliseconds => waits++);
            }
            catch (ClipboardSnapshot.Refused error)
            {
                refusalCode = error.Code;
            }

            Check(refusalCode == 3 && sourceReads == 3 && waits == 2, "an unverified empty view is refused after bounded retries rather than becoming an empty backup");
            var genuinelyEmpty = ClipboardSnapshot.ReadSource(() => null, () => 41u, 41, () => true, format => false, milliseconds =>
            {
                throw new Exception("unnecessary empty retry");
            });
            Check(genuinelyEmpty.GetFormats(false).Length == 0, "a natively verified empty clipboard remains a valid zero-format backup");
            uint changing = 41;
            refusalCode = 0;
            try
            {
                ClipboardSnapshot.ReadSource(() =>
                {
                    changing++;
                    return readySource;
                }, () => changing, 41, () => false, format => false, milliseconds =>
                {
                    throw new Exception("new clipboard must not retry");
                });
            }
            catch (ClipboardSnapshot.Refused error)
            {
                refusalCode = error.Code;
            }

            Check(refusalCode == 5, "a clipboard change while acquiring the view cannot be accepted or retried as the old clipboard");
            bool cleared = false, set = false;
            Check(ClipboardSnapshot.RestoreData(new DataObject(), () =>
            {
                cleared = true;
                return true;
            }, data => set = true) && cleared && !set, "a zero-format backup restores genuine emptiness instead of publishing an empty OLE data object");
            Check(!ClipboardSnapshot.RestoreData(new DataObject(), () => false, data =>
            {
                throw new Exception("unsafe empty restore fallback");
            }), "failed ownership-checked clearing never falls back to replacing a newer clipboard");
            var explicitEmptyText = new DataObject();
            explicitEmptyText.SetData(DataFormats.UnicodeText, false, "");
            set = false;
            Check(ClipboardSnapshot.RestoreData(explicitEmptyText, () =>
            {
                throw new Exception("explicit text must retain its format");
            }, data => set = ReferenceEquals(data, explicitEmptyText)) && set, "an explicitly empty text format is retained rather than cleared as no data");
            byte[] encoded;
            using (var output = new MemoryStream())
            {
                ClipboardSnapshot.Encode(output, new ClipboardSnapshot(Sample(), 41));
                encoded = output.ToArray();
            }

            ClipboardSnapshot snapshot;
            using (var input = new MemoryStream(encoded))
                snapshot = ClipboardSnapshot.Decode(input);
            Check(snapshot.Sequence == 41 && snapshot.Text == "Test \ud800 text कṛṣṇa\r\n", "UTF-16 units and sequence survive without encoder fallback");
            Check(snapshot.Data.GetFormats(false).Length == 4, "all advertised formats are preserved");
            Check(((byte[])snapshot.Data.GetData("snapshot-bytes", false)).SequenceEqual(new byte[] { 1, 0, 255 }), "opaque bytes are preserved");
            Check(((MemoryStream)snapshot.Data.GetData("HTML Format", false)).ToArray().SequenceEqual(new byte[] { 9, 8, 7 }), "rich-text stream bytes are preserved");
            Check(((string[])snapshot.Data.GetData(DataFormats.FileDrop, false)).SequenceEqual(new[] { "first", "second" }), "file-drop strings are preserved");
            using (var bitmap = new Bitmap(2, 2))
            using (var bytes = new MemoryStream())
            {
                bitmap.SetResolution(120, 144);
                bitmap.SetPixel(1, 1, Color.FromArgb(127, 3, 10, 200));
                var data = new DataObject();
                data.SetData(DataFormats.Bitmap, false, bitmap);
                ClipboardSnapshot.Encode(bytes, new ClipboardSnapshot(data, 41));
                bytes.Position = 0;
                using (var copy = (Bitmap)ClipboardSnapshot.Decode(bytes).Data.GetData(DataFormats.Bitmap, false))
                {
                    Check(copy.Size == bitmap.Size && copy.GetPixel(1, 1).ToArgb() == bitmap.GetPixel(1, 1).ToArgb(), "bitmap dimensions, pixels and alpha survive");
                    Check(Math.Abs(copy.HorizontalResolution - 120) < 0.1 && Math.Abs(copy.VerticalResolution - 144) < 0.1, "bitmap DPI survives");
                }
            }

            var unsupported = new DataObject();
            unsupported.SetData("unsupported", false, new object ());
            bool refused = false;
            try
            {
                using (var output = new MemoryStream())
                    ClipboardSnapshot.Encode(output, new ClipboardSnapshot(unsupported, 41));
            }
            catch (InvalidDataException)
            {
                refused = true;
            }

            Check(refused, "CLR/COM object deserialization is never a wire fallback");
            foreach (int length in new[]
            {
                0,
                1,
                15,
                encoded.Length - 1
            }

            )
                Reject(encoded.Take(length).ToArray());
            var badHeader = (byte[])encoded.Clone();
            badHeader[0] ^= 1;
            Reject(badHeader);
            var badVersion = (byte[])encoded.Clone();
            badVersion[4] = 2;
            Reject(badVersion);
            var badCount = (byte[])encoded.Clone();
            Buffer.BlockCopy(BitConverter.GetBytes(129), 0, badCount, 12, 4);
            Reject(badCount);
            var badLength = (byte[])encoded.Clone();
            Buffer.BlockCopy(BitConverter.GetBytes(int.MaxValue), 0, badLength, 16, 4);
            Reject(badLength);
            Reject(encoded.Concat(new byte[] { 0 }).ToArray());
            using (var bytes = new MemoryStream())
            {
                var one = new DataObject();
                one.SetData("X", false, "Y");
                ClipboardSnapshot.Encode(bytes, new ClipboardSnapshot(one, 41));
                byte[] wrongType = bytes.ToArray();
                wrongType[22] = 255;
                Reject(wrongType);
                byte[] negative = bytes.ToArray();
                Buffer.BlockCopy(BitConverter.GetBytes(-1), 0, negative, 23, 4);
                Reject(negative);
                byte[] duplicate = bytes.ToArray().Concat(bytes.ToArray().Skip(16)).ToArray();
                Buffer.BlockCopy(BitConverter.GetBytes(2), 0, duplicate, 12, 4);
                Reject(duplicate);
            }

            foreach (string mode in new[]
            {
                "good",
                "exit",
                "stall",
                "bad",
                "wrong",
                "changed"
            }

            )
            {
                int pid = 0, reads = 0;
                var clock = Stopwatch.StartNew();
                var result = ClipboardSnapshot.Capture(() =>
                {
                    var child = Start(mode == "changed" ? "good" : mode);
                    pid = child.Id;
                    return child;
                }, () => mode == "changed" && Interlocked.Increment(ref reads) > 1 ? 42u : 41u, mode == "stall" ? 200 : 2500);
                Check(mode == "good" ? result != null && result.Text == snapshot.Text : result == null, "child outcome is handled without affecting the caller: " + mode);
                Check(!Alive(pid), "only the owned capture child is cleaned up: " + mode);
                if (mode == "stall")
                    Check(clock.ElapsedMilliseconds < 1500, "provider hang has a bounded deadline");
            }

            long failureTime = 0;
            var failures = new ClipboardCaptureFailures(() => failureTime);
            int attempts = 0;
            Func<string, Process> attempt = mode =>
            {
                attempts++;
                return Start(mode);
            };
            var priorTrace = ClipboardSnapshot.Trace;
            try
            {
                ClipboardSnapshot.Trace = message =>
                {
                    throw new InvalidOperationException("diagnostic sink failed");
                };
                Check(ClipboardSnapshot.Capture(() => attempt("exit"), () => 41u, 2500, failures) == null, "provider death is contained even if diagnostics fail");
                Check(ClipboardSnapshot.LastFailure.Contains("23"), "abnormal helper exit code remains available when diagnostics fail");
                Check(ClipboardSnapshot.Capture(() => attempt("good"), () => 41u, 2500, failures) == null && attempts == 1, "unchanged bad clipboard does not create a loop of crashing helpers");
                failureTime = 2000;
                Check(ClipboardSnapshot.Capture(() => attempt("good"), () => 41u, 2500, failures) != null && attempts == 2, "an eligible request can recover from provider death even when diagnostics fail");
                Check(ClipboardSnapshot.Capture(() => attempt("wrong"), () => 42u, 2500, failures) != null && attempts == 3, "new clipboard data permits capture again without restarting the caller");
            }
            finally
            {
                ClipboardSnapshot.Trace = priorTrace;
            }

            // A valid frame is not success until its owned helper exits cleanly.
            // Faults after closing stdout used to bypass the unchanged-sequence
            // failure cache and launch another crashing child on every request.
            foreach (string mode in new[]
            {
                "complete-exit",
                "complete-stall"
            }

            )
            {
                var lateFailures = new ClipboardCaptureFailures(() => 0L);
                int lateAttempts = 0, latePid = 0;
                Func<Process> lateStart = () =>
                {
                    lateAttempts++;
                    var child = Start(mode);
                    latePid = child.Id;
                    return child;
                };
                Check(ClipboardSnapshot.Capture(lateStart, () => 41u, 2500, lateFailures) == null, "completed frame with unsuccessful exit is rejected: " + mode);
                Check(!Alive(latePid), "late failed child is cleaned up: " + mode);
                Check(ClipboardSnapshot.Capture(lateStart, () => 41u, 2500, lateFailures) == null && lateAttempts == 1, "late provider failure blocks another child for unchanged data: " + mode);
                Check(ClipboardSnapshot.Capture(() => Start("wrong"), () => 42u, 2500, lateFailures) != null, "new clipboard sequence permits capture after late failure: " + mode);
            }

            var unsupportedFailures = new ClipboardCaptureFailures();
            Check(ClipboardSnapshot.Capture(() => Start("unsupported"), () => 41u, 2500, unsupportedFailures) == null, "normally unsupported data is declined");
            Check(ClipboardSnapshot.Capture(() => Start("good"), () => 41u, 2500, unsupportedFailures) != null, "unsupported data does not poison retries for the current sequence");
            var emptyViewFailures = new ClipboardCaptureFailures();
            Check(ClipboardSnapshot.Capture(() => Start("empty-view"), () => 41u, 2500, emptyViewFailures) == null && ClipboardSnapshot.LastFailure == "clipboard helper could not see the nonempty clipboard", "empty-view refusal is diagnosed without exposing contents");
            Check(ClipboardSnapshot.Capture(() => Start("good"), () => 41u, 2500, emptyViewFailures) != null, "normal coded refusal does not poison later captures of the same sequence");
            var unknownFailures = new ClipboardCaptureFailures(() => 0L);
            Check(ClipboardSnapshot.Capture(() => Start("sequence-unavailable"), () => 41u, 2500, unknownFailures) == null && ClipboardSnapshot.LastFailure == "clipboard sequence unavailable", "helper's unavailable-sequence refusal is diagnosed as a safe refusal");
            Check(ClipboardSnapshot.Capture(() => Start("good"), () => 41u, 2500, unknownFailures) != null, "helper's unavailable sequence does not quarantine a known clipboard item");
            var startFailures = new ClipboardCaptureFailures();
            Check(ClipboardSnapshot.Capture(() =>
            {
                throw new IOException("fixture startup failure");
            }, () => 41u, 2500, startFailures) == null, "child startup failure is contained");
            Check(ClipboardSnapshot.Capture(() => Start("good"), () => 41u, 2500, startFailures) != null, "startup failure does not poison retries for the current sequence");
            long now = 0;
            var recovery = new ClipboardCaptureFailures(() => now);
            int recoveryAttempts = 0;
            Func<Process> recoveryStart = () =>
            {
                recoveryAttempts++;
                return Start("good");
            };
            var messages = new System.Collections.Generic.List<string>();
            priorTrace = ClipboardSnapshot.Trace;
            try
            {
                ClipboardSnapshot.Trace = message =>
                {
                    messages.Add(message);
                    ClipboardSnapshot.LastFailure = "nested diagnostic changed thread state";
                };
                Check(ClipboardSnapshot.Capture(recoveryStart, () => 41u, 2500, recovery, value => ClipboardSnapshot.Verification.Mismatch, "app=fixture") == null, "native verification refusal never returns an unprotected snapshot");
                Check(ClipboardSnapshot.LastFailure == "native Unicode snapshot verification failed", "verification failure has a specific diagnostic");
                now = 2000;
                Check(ClipboardSnapshot.Capture(recoveryStart, () => 41u, 2500, recovery, value => ClipboardSnapshot.Verification.Mismatch, "app=fixture") == null && recoveryAttempts == 2, "failed verification consumes a recovery retry");
                Check(!messages.Any(message => message.Contains("recovered")), "a clean child frame alone cannot claim recovery");
                Check(ClipboardSnapshot.Capture(recoveryStart, () => 41u, 2500, recovery) == null && recoveryAttempts == 2, "verification failure preserves the cooldown");
                now = 12000;
                Check(ClipboardSnapshot.Capture(recoveryStart, () => 41u, 2500, recovery, value => ClipboardSnapshot.Verification.Valid, "app=fixture") != null, "second recovery may succeed after complete validation");
                Check(messages.Any(message => message.Contains("app=fixture") && message.Contains("recovered after retry 2/2")), "recovery diagnostic identifies the requesting application and attempt");
                Check(messages.All(message => !message.Contains("कṛṣṇa") && !message.Contains("snapshot-bytes")), "diagnostics contain no captured text or format names");
                uint current = 41;
                Check(ClipboardSnapshot.Capture(recoveryStart, () => current, 2500, recovery, value =>
                {
                    current = 42;
                    return ClipboardSnapshot.Verification.Valid;
                }) == null, "clipboard replacement during verification cannot authorize capture");
                Check(ClipboardSnapshot.Capture(() => Start("wrong"), () => 42u, 2500, recovery) != null, "changed clipboard during verification receives a fresh budget");
                int sequenceReads = 0;
                Check(ClipboardSnapshot.Capture(recoveryStart, () => ++sequenceReads >= 4 ? 42u : 41u, 2500, recovery, value => ClipboardSnapshot.Verification.Valid) == null, "last sequence check after helper cleanup can still discard a stale snapshot");
            }
            finally
            {
                ClipboardSnapshot.Trace = priorTrace;
            }

            Console.WriteLine("Clipboard snapshot isolation: " + checks + " assertions; exact typed copies, invalid data, child death, timeout and changed sequence; no system clipboard.");
            return checks;
        }
    }
}
