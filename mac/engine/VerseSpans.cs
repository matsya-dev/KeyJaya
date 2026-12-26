// KeyJaya for Mac: span merging copied verbatim from KeyJaya's windows/src/WordSelection.cs
// (MergeVerseSpans). The rest of WordSelection.cs drives Word for Windows and isn't built here.
// Merges adjacent forced italic spans separated only by spaces/punctuation, so an inserted verse
// is one italic run, and never swallows an explicit roman span.
using System.Collections.Generic;

namespace KeyJaya
{
    public static class WordSelection
    {
        public static ItalicSpan[] MergeVerseSpans(string output, ItalicSpan[] input)
        {
            if (input == null)
                return null;
            var merged = new List<ItalicSpan>();
            foreach (var span in input)
            {
                if (merged.Count > 0)
                {
                    var previous = merged[merged.Count - 1];
                    int begin = previous.Start + previous.Length;
                    bool gap = span.Start >= begin;
                    for (int n = begin; gap && n < span.Start; n++)
                        gap = n < output.Length && (char.IsWhiteSpace(output[n]) || char.IsPunctuation(output[n]));
                    if (previous.Italic && span.Italic && previous.Force && span.Force && gap)
                    {
                        merged[merged.Count - 1] = new ItalicSpan(previous.Start, span.Start + span.Length - previous.Start, true);
                        continue;
                    }
                }

                merged.Add(span);
            }

            return merged.ToArray();
        }
    }
}
