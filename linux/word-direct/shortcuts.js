"use strict";
globalThis.KeyJayaShortcuts = (() => {
  const reserved = new Set(["Ctrl+C","Ctrl+Shift+J","Backspace","Enter"]);
  const named = new Set(["Backquote","Plus","Space","Insert","Delete","Home","End","PageUp","PageDown",
    "ArrowLeft","ArrowRight","ArrowUp","ArrowDown","Tab","Enter","Backspace"]);
  const ctrlTap = value => value === "ControlLeft" || value === "ControlRight";
  function valid(value,word) {
    if (ctrlTap(value)) return word;
    if (typeof value!=="string" || value.length>40 || reserved.has(value)) return false;
    for (const prefix of ["Ctrl+","Alt+","Shift+","Super+"]) {
      if (value.startsWith(prefix)) value=value.slice(prefix.length);
    }
    return named.has(value) || /^F(?:[1-9]|1\d|2[0-4])$/.test(value) ||
      (value.length===1 && value>="!" && value<="~" && !/[a-z+`]/.test(value));
  }
  function binding(e) {
    if (e.getModifierState("AltGraph")) return "";
    if (e.key==="Control") return e.altKey || e.shiftKey || e.metaKey ? "" : e.code;
    const key = e.key==="`" ? "Backquote" : e.key===" " ? "Space" : e.key==="+" ? "Plus" :
      /^[a-z]$/.test(e.key) ? e.key.toUpperCase() : e.key;
    return (e.ctrlKey?"Ctrl+":"")+(e.altKey?"Alt+":"")+(e.shiftKey?"Shift+":"")+(e.metaKey?"Super+":"")+key;
  }
  return {ctrlTap,binding,validPair:(word,letter)=>word!==letter && valid(word,true) && valid(letter,false)};
})();
