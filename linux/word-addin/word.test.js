"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const encoding = require("./encoding.js");
const {controller} = require("./word.js");

// Exercise the controller, not an Office installation. Model only documented
// WordApi 1.3 operations. Reads return snapshots taken at context.sync(), and
// writes, font assignment and native selection are applied in queue order.
function host(text, {font = "Aptos", selection = [text.length, text.length],
                     caretFont = null, lookup, personalTrigger, plain = false, readOnly = false, corruptSearch = false} = {}) {
    const h = {text, selection, caretFont, readOnly, corruptSearch, edits: [], queries: [],
               fonts: Array(text.length).fill(font)};
    let queue = [];
    const enqueue = f => queue.push(f);
    const ctx = {
        async sync() {
            const pending = queue;
            queue = [];
            for (const command of pending) command();
        },
        document: {getSelection: () => range(...h.selection)},
    };
    const range = (lo, hi) => {
        const obj = {lo, hi, load(prop) {
            assert.equal(prop, "text");
            enqueue(() => { obj.text = h.text.slice(obj.lo, obj.hi); });
        }};
        obj.font = {
            load(prop) {
                assert.equal(prop, "name");
                enqueue(() => {
                    if (obj.lo === obj.hi) {
                        this.loaded = h.caretFont ?? h.fonts[Math.max(0, obj.lo - 1)] ?? font;
                    } else {
                        const set = new Set(h.fonts.slice(obj.lo, obj.hi));
                        this.loaded = set.size === 1 ? [...set][0] : "";
                    }
                });
            },
            get name() { assert.ok("loaded" in this, "font.name read before load/sync"); return this.loaded; },
            set name(value) { enqueue(() => { h.fonts.fill(value, obj.lo, obj.hi); }); },
        };
        obj.getRange = which => {
            assert.ok(["Start", "End", "Content"].includes(which));
            return range(which === "End" ? obj.hi : obj.lo, which === "Start" ? obj.lo : obj.hi);
        };
        obj.paragraphs = {getFirst: () => ({
            getRange(which) {
                assert.equal(which, "Content");
                const begin = h.text.substring(0, obj.lo).lastIndexOf("\n") + 1;
                const next = h.text.indexOf("\n", obj.lo);
                return range(begin, next < 0 ? h.text.length : next);
            },
        })};
        obj.expandTo = other => range(Math.min(obj.lo, other.lo), Math.max(obj.hi, other.hi));
        obj.search = (query, opts) => {
            assert.deepEqual(opts, {matchCase:true, matchWildcards:false, matchWholeWord:false});
            const coll = {load(prop) {
                assert.ok(["items/text", "text", "items"].includes(prop));
                enqueue(() => {
                    const items = [];
                    let i = obj.lo;
                    while (i < obj.hi && (i = h.text.indexOf(query, i)) >= 0 && i + query.length <= obj.hi) {
                        const match = range(i, i + query.length);
                        match.text = h.text.slice(i, i + query.length);
                        items.push(match);
                        i += query.length;
                    }
                    this.items = h.corruptSearch ? items.slice(0, -1) : items;
                });
            }};
            return coll;
        };
        obj.compareLocationWith = other => {
            const result = {};
            enqueue(() => {result.value = obj.lo === other.lo && obj.hi === other.hi ? "Equal" : "Unrelated";});
            return result;
        };
        obj.insertText = (replacement, where) => {
            assert.equal(where, "Replace");
            const inserted = range(obj.lo, obj.lo + replacement.length);
            enqueue(() => {
                if (h.readOnly) throw new Error("AccessDenied");
                h.edits.push([obj.lo, obj.hi, replacement]);
                h.text = h.text.slice(0, obj.lo) + replacement + h.text.slice(obj.hi);
                h.fonts.splice(obj.lo, obj.hi - obj.lo, ...Array(replacement.length).fill("(inherited)"));
            });
            return inserted;
        };
        obj.select = which => {
            assert.equal(which, "End");
            enqueue(() => {h.selection = [obj.hi, obj.hi];});
        };
        return obj;
    };
    h.act = controller({
        run: cb => cb(ctx),
        plainMode: async () => plain,
        personalTrigger,
        encoding,
        lookup: async term => {
            h.queries.push(term);
            return lookup ? lookup(term, h) : [];
        },
    }).act;
    return h;
}

test("the Word add-in uses the personal expansion ahead of a factory trigger", async () => {
    const h = host("MD", {font:"ScaGoudy", personalTrigger: async key => key==="MD" ? "Śrī Guru" : null});
    await h.act("word");
    assert.equal(h.text, "Çré Guru");
    assert.deepEqual(h.selection, [8,8]);
    assert.deepEqual(h.queries, []);
});

test("No diacritics keeps the ScaGoudy font and expands only the short trigger", async () => {
    const doc = host("K", {font:"ScaGoudy", plain:true});
    await doc.act("word");
    assert.equal(doc.text, "Krsna");
    assert.deepEqual(doc.fonts, Array(5).fill("ScaGoudy"));
    assert.deepEqual(doc.selection, [5,5]);
    assert.deepEqual(doc.queries, []);
    const ordinary = host("raja", {plain:true});
    await ordinary.act("word"); await ordinary.act("letter");
    assert.equal(ordinary.text, "raja");
    assert.deepEqual(ordinary.edits, []);
});

for (const [font,result,letter] of [["ScaGoudy","Kåñëa","ñ"],["Aptos","Kṛṣṇa","ṣ"]]) {
    test(font + " converts only the last whole K at the caret and preserves its font", async () => {
        const d = host("K.\nK / K.", {font, selection:[8,8]});
        assert.match(await d.act("font"), new RegExp(font));
        const tail = d.text.indexOf(".", d.text.indexOf("/"));
        d.selection = [tail, tail];
        await d.act("word");
        assert.equal(d.text, "K.\nK / " + result + ".");
        assert.deepEqual(d.queries, []);
        assert.deepEqual(d.edits, [[tail-1, tail, result]]);
        assert.deepEqual(d.selection, [tail-1+result.length, tail-1+result.length]);
        assert.ok(d.fonts.every(name => name === font));
    });
    test(font + " reads a selected dictionary word and changes just the selected range", async () => {
        const d = host("Krishna Krishna", {font, selection:[8,15], lookup(t) {
            assert.equal(t, "Krishna"); return ["Kṛṣṇa"];
        }});
        await d.act("word");
        assert.equal(d.text, "Krishna " + result);
        assert.deepEqual(d.queries, ["Krishna"]);
        assert.deepEqual(d.edits, [[8,15,result]]);
        assert.ok(d.fonts.every(name => name === font));
    });
    test(font + " cycles one letter and leaves adjacent text unchanged", async () => {
        const d = host("s s.", {font, selection:[3,3]});
        await d.act("letter");
        assert.equal(d.text, "s " + letter + ".");
        assert.deepEqual(d.edits, [[2,3,letter]]);
    });
}
test("mixed selection, mixed word and differing caret encoding decline without a write", async () => {
    for (const variant of ["selection","target","caret"]) {
        const d = host("SP", {font:"ScaGoudy",selection:variant === "selection" ? [0,2] : [2,2]});
        if (variant === "caret") d.caretFont = "Aptos";
        else d.fonts[0] = "Aptos";
        await assert.rejects(d.act("word"), /font|encoding/i);
        assert.deepEqual(d.edits, []);
    }
});
test("disabled or missing font, empty caret and middle of a word cannot replace text", async () => {
    for (const [text,at,font] of [["K",1,"Inbenb"],["K",1,""],["",0,"Aptos"],["Krishna",1,"Aptos"]]) {
        const d = host(text,{font,selection:[at,at]});
        await assert.rejects(d.act("word"));
        assert.deepEqual(d.edits, []);
    }
});
test("moved caret, font change and concurrent document edit during lookup prevent replacement", async () => {
    for (const effect of [
        d => {d.selection = [0,0];}, d => {d.caretFont = "ScaGoudy";},
        d => {d.caretFont = "Georgia";}, d => {d.fonts.fill("ScaGoudy",0,7);},
        d => {d.text = "Vrishna";},
    ]) {
        const d = host("Krishna",{lookup(term,doc) {effect(doc); return ["Kṛṣṇa"];}});
        await assert.rejects(d.act("word"), /changed/i);
        assert.deepEqual(d.edits, []);
    }
});
test("search returning an earlier duplicate or no matching range does not edit the document", async () => {
    for (const text of ["K / K","K"]) {
        const d = host(text,{corruptSearch:true});
        await assert.rejects(d.act("word"), /changed|verify/i);
        assert.deepEqual(d.edits, []);
    }
});
test("rejected edits in a protected document do not fall back to a paste or lose the selection", async () => {
    const d = host("SP", {readOnly:true, selection:[0,2]});
    await assert.rejects(d.act("word"), /AccessDenied/);
    assert.equal(d.text,"SP");
    assert.deepEqual(d.selection,[0,2]);
    assert.deepEqual(d.edits,[]);
    d.readOnly = false;
    await d.act("word");
    assert.equal(d.text,"Śrīla Prabhupāda");
});
test("unrecognized dictionary input does not edit and overlapping commands do not race", async () => {
    let release, started;
    const startedLooking = new Promise(resolve => {started = resolve;});
    const d = host("unknown", {lookup() {
        started();
        return new Promise(resolve => {release = resolve;});
    }});
    const action = d.act("word");
    await startedLooking;
    assert.match(await d.act("letter"), /wait/i);
    release([]);
    assert.match(await action, /no conversion/i);
    assert.deepEqual(d.edits, []);
});
