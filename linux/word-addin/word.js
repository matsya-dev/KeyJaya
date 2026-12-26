// Use Word ranges rather than the fonts of the browser, ribbon or add-in.
(function (root, factory) {
    const api = factory();
    if (typeof module === "object" && module.exports) module.exports = api;
    else root.KeyJayaWord = api;
})(globalThis, function () {
    "use strict";
    const token = /^[\p{L}\p{M}0-9]+(?:-[\p{L}\p{M}0-9]+)*$/u;
    const trailingToken = /[\p{L}\p{M}0-9]+(?:-[\p{L}\p{M}0-9]+)*$/u;
    const limit = 96;
    function reason(text) { throw new Error(text); }
    function modeOf(range, enc) {
        const name = range.font.name;
        const mode = enc.resolveFont(name);
        if (!mode) reason("Word reported a mixed, unavailable, or unsupported font. No text was changed.");
        return {name, mode};
    }
    function controller({run, encoding, lookup, personalTrigger, plainMode = () => false}) {
        let busy = false;
        async function act(kind) {
            if (busy) return "Wait for the previous conversion.";
            if (!["font", "word", "letter"].includes(kind)) throw new Error("Unknown Word command.");
            busy = true;
            try {
                return await run(async ctx => {
                    const selection = ctx.document.getSelection();
                    selection.load("text"); selection.font.load("name");
                    await ctx.sync();
                    const initial = selection.text;
                    const at = modeOf(selection, encoding);
                    if (kind === "font") return at.name + " · " + (at.mode === "balaram" ? "Balaram legacy" : "Unicode");
                    const outputMode = await plainMode() ? "plain" : at.mode;
                    if (outputMode === "plain" && kind === "letter") return "Letter cycling is off in No diacritics mode.";
                    let target = selection;
                    let text = initial;
                    if (!text) {
                        const caret = selection.getRange("Start");
                        const paragraph = selection.paragraphs.getFirst().getRange("Content");
                        const prefix = paragraph.getRange("Start").expandTo(caret);
                        prefix.load("text");
                        // Do not expand part of a word if the user moved the caret into it.
                        const suffix = caret.expandTo(paragraph.getRange("End"));
                        if (kind === "word") suffix.load("text");
                        await ctx.sync();
                        if (kind === "word" && /^[\p{L}\p{M}0-9-]/u.test(suffix.text))
                            reason("Place the caret after the complete word or select it.");
                        text = kind === "letter" ? Array.from(prefix.text).pop() : prefix.text.match(trailingToken)?.[0];
                        if (!text || text.length > limit || (kind === "letter" && !encoding.nextLetter(text, at.mode)))
                            reason("There is no convertible word or letter immediately before the caret.");
                        const matches = prefix.search(text, {matchCase:true, matchWildcards:false, matchWholeWord:false});
                        matches.load("items/text"); await ctx.sync();
                        const match = matches.items.at(-1);
                        if (!match || match.text !== text) reason("Word could not verify the text next to the caret.");
                        const touches = match.getRange("End").compareLocationWith(caret);
                        await ctx.sync();
                        if (touches.value !== "Equal") reason("The document changed. Try again.");
                        target = match;
                    }
                    if (text.length > limit || (kind === "word" ? !token.test(text) : [...text].length !== 1))
                        reason("Select one complete word or one letter.");
                    target.font.load("name"); await ctx.sync();
                    const original = modeOf(target, encoding);
                    if (at.mode !== original.mode) reason("The word and caret use different encodings. Select the word to convert it.");
                    let result;
                    if (kind === "letter") result = encoding.nextLetter(text, original.mode);
                    else {
                        const values = await encoding.wordCandidates(text, outputMode, lookup, personalTrigger);
                        result = values.find(v => v !== text);
                    }
                    if (!result || result === text) return "No conversion for this text.";
                    // A native query or dictionary lookup can finish after a click, a remote edit,
                    // or a toolbar font change. Recheck the document immediately before writing.
                    const now = ctx.document.getSelection();
                    const same = now.compareLocationWith(selection);
                    now.load("text"); now.font.load("name");
                    target.load("text"); target.font.load("name");
                    const anchored = initial ? null : target.getRange("End").compareLocationWith(now.getRange("Start"));
                    await ctx.sync();
                    if (same.value !== "Equal" || (anchored && anchored.value !== "Equal") ||
                        now.text !== initial || now.font.name !== at.name || target.text !== text || target.font.name !== original.name)
                        reason("The text, selection, or font changed. Try again.");
                    const inserted = target.insertText(result, "Replace");
                    // Explicitly retain the source family, including a legacy family whose
                    // code points would otherwise render as accented Latin in another font.
                    inserted.font.name = original.name;
                    inserted.select("End");
                    await ctx.sync();
                    if (outputMode === "plain") return "Expanded without diacritics.";
                    return "Converted using " + original.name + " (" + (original.mode === "balaram" ? "Balaram legacy" : "Unicode") + ").";
                });
            } finally { busy = false; }
        }
        return {act};
    }
    return {controller};
});
