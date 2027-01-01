// Pinned KeyJaya 1.9.11 Core.cs EncodingMap and SingleLetters.cs, MIT.
// Office reports an empty font name for some nonuniform ranges. Decline edits
// in those ranges rather than writing one encoding across dissimilar runs.
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory(require("./encoding-data.js"));
  else root.KeyJayaEncoding = factory(root.KeyJayaEncodingData);
})(globalThis, function (data) {
  "use strict";
  const indic = "āīūṛṝḷḹṅñṭḍṇśṣḥṁṃĀĪŪṚṜḶḸṄÑṬḌṆŚṢḤṀṂ";
  const legacy = "äéüåèÿýìïöòëçñùààÄÉÜÅÈßÝÌÏÖÒËÇÑÙÀÀ";
  const fontKey = s => s.trim().replace(/^@+/, "").replace(/\s+/gu, " ").toLowerCase();
  const fonts = new Map(Object.entries(data.fonts).map(([n, mode]) => [fontKey(n), mode]));
  const triggers = new Map(Object.entries(data.triggers));
  const validMode = mode => mode === "unicode" || mode === "balaram" || mode === "plain";
  function resolveFont(fontName, mixed = false) {
    if (mixed || typeof fontName !== "string" || !fontKey(fontName)) return null;
    const mode = fonts.get(fontKey(fontName)) || "unicode";
    return mode === "ignore" ? null : mode;
  }
  function translate(s, from, to) {
    return Array.from(s, ch => {
      const i = from.indexOf(ch);
      return i < 0 ? ch : to[i];
    }).join("");
  }
  function encode(unicode, mode) {
    if (typeof unicode !== "string" || !validMode(mode)) return null;
    if (mode === "plain") return unicode.normalize("NFD").replace(/\p{Mn}/gu,"").normalize("NFC");
    const nfc = unicode.normalize("NFC");
    return mode === "unicode" ? nfc : translate(nfc, indic, legacy);
  }
  function decode(text, mode) {
    if (typeof text !== "string" || !validMode(mode)) return null;
    return (mode === "balaram" ? translate(text.normalize("NFC"), legacy, indic) : text).normalize("NFC");
  }
  function passage(text, destination) {
    if (typeof text !== "string" || (destination !== "unicode" && destination !== "balaram")) return null;
    const [from, to] = destination === "unicode" ? [legacy, indic] : [indic, legacy];
    // Preserve the exact representation of unrelated text. Compose common
    // decomposed diacritics only when the resulting letter has a mapping.
    return text.replace(/[^\p{M}]\p{M}*/gu, cluster => {
      const normalized = cluster.normalize("NFC");
      const mapped = translate(normalized, from, to);
      return mapped === normalized ? cluster : mapped;
    });
  }
  function shortTrigger(token, mode) {
    const pair = triggers.get(token);
    if (!pair || !validMode(mode)) return null;
    if (mode === "unicode") return pair[0];
    if (mode === "balaram" && pair.length === 2) return pair[1];
    return encode(pair[0], mode);
  }
  function scripture(token, mode) {
    const match = /^BG((\d+)\.(\d+)(?:[-‑–](?:(\d+)\.)?(\d+))?)(VT|V|T)?(R)?$/i.exec(token);
    if (!match) return null;
    const [, number, chapter, verse, endChapter, end, suffix, cited] = match;
    if (endChapter && endChapter !== chapter) return null;
    const first = Number(verse), last = end ? Number(end) : first;
    if (first < 1 || last < first || last > 2147483647 || last - first >= 200) return null;
    const kind = (suffix || "V").toUpperCase();
    const parts = [];
    let pending = "";
    for (let i = first; i <= last; i++) {
      const key = "BG" + chapter + "." + (end ? i : verse);
      if (kind.includes("T")) {
        const translation = data.scripture[key + "T"];
        if (!translation) return null;
        if (pending && translation !== pending) parts.push(pending);
        pending = translation;
      }
      if (kind.includes("V")) {
        const text = data.scripture[key];
        if (!text) return null;
        parts.push(text);
      }
    }
    if (pending) parts.push(pending);
    if (cited) parts.push("Bhagavad-gītā " + number);
    return encode(parts.join("\n\n").replaceAll("\n", "\u2028"), mode);
  }
  const lower = ["aā", "iī", "uū", "rṛṝ", "lḷḹ", "nṇṅñ", "sṣś", "tṭ", "dḍ", "hḥ", "mṃṁ"];
  const unicodeRows = [...lower, ...lower.map(row => row.toUpperCase())];
  const balaramRows = unicodeRows.map(row => [...new Set(encode(row, "balaram"))].join(""));
  function nextLetter(text, mode, previousMode = null) {
    if (typeof text !== "string" || !validMode(mode) || mode === "plain") return null;
    const ch = text.normalize("NFC");
    if ([...ch].length !== 1 || ![...unicodeRows, ...balaramRows].some(row => row.includes(ch))) return null;
    if (validMode(previousMode) && previousMode !== mode) {
      const normalized = encode(decode(ch, previousMode), mode);
      if (normalized !== ch) return normalized;
    }
    for (const row of mode === "unicode" ? unicodeRows : balaramRows) {
      const i = row.indexOf(ch);
      if (i >= 0) return row[(i + 1) % row.length];
    }
    const normalized = mode === "balaram" ? encode(ch, mode) : decode(ch, "balaram");
    return normalized === ch ? null : normalized;
  }
  // lookup(unicodeInput) returns the shared dictionary's already-cased Unicode
  // candidates. Preserve exact factory trigger output; never uppercase legacy
  // text (uppercase Balaram Ḷ is stored as ß).
  async function wordCandidates(text, mode, lookup, personalTrigger) {
    if (!text || typeof text !== "string" || !validMode(mode)) return [];
    const personal = personalTrigger && /^[a-z0-9]{1,96}$/i.test(text) ? await personalTrigger(text) : null;
    const exact = personal === false ? null : personal ? encode(personal, mode) : shortTrigger(text, mode);
    if (exact !== null) return exact === text ? [] : [exact];
    if (mode === "plain" && !/^[0-9]/.test(text)) return [];
    const values = await lookup(decode(text, mode));
    if (!Array.isArray(values)) throw new TypeError("Expected Unicode dictionary candidates as an array");
    return [...new Set(values.filter(v => typeof v === "string" && v).map(v => encode(v, mode)))].filter(v => v !== text);
  }
  return Object.freeze({resolveFont, encode, decode, passage, shortTrigger, scripture, nextLetter, wordCandidates});
});
