"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const api = require("./encoding.js");

test("passage encoding composes mapped letters and preserves unrelated combining marks", () => {
  assert.equal(api.passage("R\u0304\u0323 — e\u0301 ṃṁ", "balaram"), "È — e\u0301 àà");
  assert.equal(api.passage("Kåñëa\nC\u0327re\u0301", "unicode"), "Kṛṣṇa\nŚrī");
});

test("Gita ranges use the whole reference and group a shared translation once", () => {
  const get = token => api.scripture(token, "unicode");
  const gap = "\u2028\u2028";
  const verses = [16, 17, 18].map(n => get("BG1." + n));
  const translation = get("BG1.16T");
  assert.ok(verses.every(Boolean) && translation);
  assert.equal(get("bg1.16–1.18vt"), [...verses, translation].join(gap));
  assert.equal(get("BG1.16-18T"), translation);
  assert.equal(get("BG18.76-78"), [76, 77, 78].map(n => get("BG18." + n)).join(gap));
  assert.equal(get("bg1.16–1.18vtr"), [...verses, translation, "Bhagavad-gītā 1.16–1.18"].join(gap));
  for (const token of ["BG1.3-1", "BG1.45-47VTR", "BG1.1-2.3VTR", "BG1.1-", "BG1.1VTRR", "BG1.1RT", "BG1.1-9999999999"])
    assert.equal(get(token), null, token);
});

test("a final R adds one citation in the passage encoding", () => {
  for (const [mode, title] of [["unicode", "Bhagavad-gītā"], ["balaram", "Bhagavad-gétä"], ["plain", "Bhagavad-gita"]]) {
    for (const number of ["1.1", "1.1-3", "1.1–1.03"]) {
      for (const suffix of ["", "V", "T", "VT"]) {
        const uncited = api.scripture("BG" + number + suffix, mode);
        assert.ok(uncited);
        assert.equal(api.scripture("bg" + number + suffix.toLowerCase() + "r", mode),
          uncited + "\u2028\u2028" + title + " " + number);
      }
    }
  }
});

test("all 195 pairs match their separate pinned factory replacements exactly", () => {
  const yaml = fs.readFileSync(path.join(__dirname, "../data/source/short-trigger-defaults.yml"), "utf8");
  const rows = new Map();
  let key;
  for (const line of yaml.split(/\r?\n/)) {
    if (line.startsWith("  - trigger: ")) key = JSON.parse(line.slice("  - trigger: ".length));
    if (line.startsWith("    replace: ")) rows.set(key, JSON.parse(line.slice("    replace: ".length)));
  }
  const keys = [...rows.keys()].filter(k => /^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*>$/.test(k)).map(k => k.slice(0,-1));
  assert.equal(keys.length, 195);
  for (const k of keys) {
    assert.equal(api.shortTrigger(k, "unicode"), rows.get(k + ">"));
    assert.equal(api.shortTrigger(k, "balaram"), rows.get(k + "<"));
    const plain = api.shortTrigger(k, "plain");
    assert.equal(plain, rows.get(k + ">").normalize("NFD").replace(/\p{M}/gu,""));
    assert.match(plain, /^[\x20-\x7e]+$/);
  }
  for (const k of ["sp", "constructor", "toString", ":date", "BG1.1"]) assert.equal(api.shortTrigger(k, "unicode"), null);
  assert.equal(api.shortTrigger("SP", "balaram"), "Çréla Prabhupäda");
});

test("editorial title triggers expand exactly in all three output modes", async () => {
  const titles = [
    ["BIKC", "Brahmacarya in Kṛṣṇa Consciousness", "Brahmacarya in Kåñëa Consciousness", "Brahmacarya in Krsna Consciousness"],
    ["GTIL", "Glimpses of Traditional Indian Life", "Glimpses of Traditional Indian Life", "Glimpses of Traditional Indian Life"],
    ["MAMOSP", "Mood and Mission of Śrīla Prabhupāda", "Mood and Mission of Çréla Prabhupäda", "Mood and Mission of Srila Prabhupada"],
    ["MMSP", "My Memories of Śrīla Prabhupāda", "My Memories of Çréla Prabhupäda", "My Memories of Srila Prabhupada"],
    ["MTYOI", "Message to the Youth of India", "Message to the Youth of India", "Message to the Youth of India"],
    ["OPIHI", "On Pilgrimage in Holy India", "On Pilgrimage in Holy India", "On Pilgrimage in Holy India"],
    ["VCEB", "Vaiṣṇava Culture and Etiquette", "Vaiñëava Culture and Etiquette", "Vaisnava Culture and Etiquette"],
    ["SBV", "Śrī Bhaktisiddhānta Vaibhava", "Çré Bhaktisiddhänta Vaibhava", "Sri Bhaktisiddhanta Vaibhava"],
    ["VP", "Vyāsa Pūjā", "Vyäsa Püjä", "Vyasa Puja"],
  ];
  const lookup = () => assert.fail("a short trigger should expand before dictionary lookup");
  for (const [key, unicode, legacy, plain] of titles) {
    for (const [mode, expected] of [["unicode", unicode], ["balaram", legacy], ["plain", plain]]) {
      assert.deepEqual(await api.wordCandidates(key, mode, lookup), [expected]);
      assert.equal(api.shortTrigger(key.toLowerCase(), mode), null);
    }
  }
});

test("known families, exact upstream style names and ambiguous font results", () => {
  const names = "Balaram BellCentennial ScaBenguit ScaCheltenham ScaFrizQuadrata ScaGoudy ScaHelvetica ScaKorinna ScaOptima ScaPalatino ScaSabon ScaTimes".split(" ");
  for (const name of names) for (const style of ["", " Bold", " Italic", " BoldItalic", " Normal"]) {
    assert.equal(api.resolveFont(name + style), "balaram");
  }
  assert.equal(api.resolveFont("  @sCaGoUdY    iTaLiC "), "balaram");
  for (const name of ["ScaGoudy Unicode", "ScaGoudy Bold Italic", "Balaram Extended", "Aptos", "Goudy"]) {
    assert.equal(api.resolveFont(name), "unicode");
  }
  for (const name of ["Inbenb", "Inbeni 11", "Inbenr 11", "Inbeno", "Indevr 20", "", " ", null, undefined]) {
    assert.equal(api.resolveFont(name), null);
  }
  assert.equal(api.resolveFont("ScaGoudy", true), null);
});

test("canonical encoding, non-injective reverse map and preservation of other scalars", () => {
  const letters = "āīūṛṝḷḹṅñṭḍṇśṣḥṁṃĀĪŪṚṜḶḸṄÑṬḌṆŚṢḤṀṂ";
  const balaram = "äéüåèÿýìïöòëçñùààÄÉÜÅÈßÝÌÏÖÒËÇÑÙÀÀ";
  assert.equal(api.encode(letters.normalize("NFD"), "balaram"), balaram);
  assert.equal(api.decode(balaram, "balaram"), letters.replaceAll("ṃ","ṁ").replaceAll("Ṃ","Ṁ"));
  assert.equal(api.encode("Kṛṣṇa 🪷", "balaram"), "Kåñëa 🪷");
  assert.equal(api.decode("Kåñëa 🪷", "balaram"), "Kṛṣṇa 🪷");
  assert.equal(api.decode("ñ", "unicode"), "ñ");
  assert.equal(api.decode("ñ", "balaram"), "ṣ");
});

test("all letter cycles wrap and skip unavailable legacy variants, with case preserved", () => {
  const small = ["aā","iī","uū","rṛṝ","lḷḹ","nṇṅñ","sṣś","tṭ","dḍ","hḥ","mṃṁ"];
  const legacy = ["aä","ié","uü","råè","lÿý","nëìï","sñç","tö","dò","hù","mà"];
  const largeLegacy = ["AÄ","IÉ","UÜ","RÅÈ","LßÝ","NËÌÏ","SÑÇ","TÖ","DÒ","HÙ","MÀ"];
  for (const [mode,rows] of [["unicode",[...small,...small.map(s=>s.toUpperCase())]],["balaram",[...legacy,...largeLegacy]]]) {
    for (const row of rows) for (let i=0;i<row.length;i++) assert.equal(api.nextLetter(row[i],mode), row[(i+1)%row.length]);
  }
  assert.equal(api.nextLetter("ñ","unicode","balaram"), "ṣ");
  assert.equal(api.nextLetter("ṣ","balaram","unicode"), "ñ");
  assert.equal(api.nextLetter("x","balaram"), null);
  assert.equal(api.nextLetter("Kr","unicode"), null);
  assert.equal(api.nextLetter("s",null), null);
});

test("deleted factory triggers fall through to ordinary word conversion", async () => {
  for (const mode of ["unicode", "balaram", "plain"]) {
    assert.deepEqual(await api.wordCandidates("MD", mode, async () => [], async () => false), []);
    assert.deepEqual(await api.wordCandidates("MD", mode, async () => [], async () => null), [api.shortTrigger("MD", mode)]);
  }
});

test("word lookup routes through the shared Unicode dictionary, applies output encoding last", async () => {
  const seen = [];
  const lookup = async text => { seen.push(text); return ["Kṛṣṇa", "Kṛṣṇa", "KṚṢṆA"]; };
  assert.deepEqual(await api.wordCandidates("Krishna","balaram",lookup), ["Kåñëa", "KÅÑËA"]);
  assert.deepEqual(seen,["Krishna"]);
  assert.deepEqual(await api.wordCandidates("Kåñëa","balaram",lookup), ["KÅÑËA"]);
  assert.equal(seen.pop(),"Kṛṣṇa");
  const unused = () => assert.fail("unexpected dictionary lookup");
  assert.deepEqual(await api.wordCandidates("K","unicode",unused), ["Kṛṣṇa"]);
  assert.deepEqual(await api.wordCandidates("K","balaram",unused), ["Kåñëa"]);
  assert.deepEqual(await api.wordCandidates("K","plain",unused), ["Krsna"]);
  assert.deepEqual(await api.wordCandidates("SP","plain",unused), ["Srila Prabhupada"]);
  assert.deepEqual(await api.wordCandidates("Krishna","plain",unused), []);
  assert.equal(api.nextLetter("s","plain"), null);
  assert.deepEqual(await api.wordCandidates("K",null,unused), []);
});

test("browser scripts supply the same API without a module loader", () => {
  const page = vm.createContext({});
  for (const name of ["encoding-data.js", "encoding.js"]) {
    vm.runInContext(fs.readFileSync(path.join(__dirname,name), "utf8"), page, {filename:name});
  }
  assert.equal(page.KeyJayaEncoding.shortTrigger("K","balaram"), "Kåñëa");
});
