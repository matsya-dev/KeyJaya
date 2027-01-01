// Per-tab session preference. Only the bundled diagnostics UI can change it.
// The separate dictionary host receives one word only on an explicit conversion.
// Nothing from the document is logged, saved, or sent over the network.
"use strict";
importScripts("shortcuts.js");
self.addEventListener("install", event => event.waitUntil(self.skipWaiting()));
const modes = new Set(["auto","balaram","unicode","plain"]);
const isTab = id => Number.isSafeInteger(id) && id >= 0;
const hosts = new Set(["word.cloud.microsoft","word.office.com","onedrive.live.com","word-edit.officeapps.live.com"]);
function supportedOrigin(s) {
  try {
    const u = new URL(s);
    return u.protocol === "https:" && (hosts.has(u.hostname) || u.hostname.endsWith(".word-edit.officeapps.live.com"));
  } catch {return false;}
}
function fromEditor(s) {
  return s?.id === chrome.runtime.id && isTab(s.tab?.id) && Number.isInteger(s.frameId) &&
    supportedOrigin(s.origin || s.url);
}
// Keep personal text in the extension's isolated editor frames. A new frame
// gets the latest snapshot. Closing the last one releases the native helper.
const triggerEditors = new Set();
let triggerHost = null, triggerSnapshot = null;
chrome.runtime.onConnect.addListener(editor => {
  if (editor.name !== "keyjaya-personal-triggers" || !fromEditor(editor.sender)) {
    editor.disconnect(); return;
  }
  triggerEditors.add(editor);
  editor.onDisconnect.addListener(() => {
    triggerEditors.delete(editor);
    if (!triggerEditors.size && triggerHost) {
      const old = triggerHost;
      triggerHost = null; triggerSnapshot = null;
      old.disconnect();
    }
  });
  if (triggerHost) {
    if (triggerSnapshot) editor.postMessage(triggerSnapshot);
    return;
  }
  const host = chrome.runtime.connectNative("org.keyjaya.word_lookup");
  triggerHost = host;
  host.onDisconnect.addListener(() => {
    void chrome.runtime.lastError;
    if (triggerHost !== host) return;
    triggerHost = null; triggerSnapshot = null;
    for (const peer of triggerEditors) peer.disconnect();
    triggerEditors.clear();
  });
  host.onMessage.addListener(message => {
    if (triggerHost !== host || !Array.isArray(message?.triggers)) return;
    triggerSnapshot = {triggers:message.triggers};
    for (const peer of triggerEditors) peer.postMessage(triggerSnapshot);
  });
  host.postMessage({watchTriggers:true});
});
function fromUi(s) {
  try {
    const u = new URL(s.url);
    return s.id === chrome.runtime.id && u.protocol === "chrome-extension:" &&
      u.hostname === chrome.runtime.id && u.pathname === "/diagnostics.html";
  } catch {return false;}
}
const key = id => "word-mode-" + id;
async function getMode(id) {
  const data=await chrome.storage.session.get(key(id));
  return modes.has(data[key(id)]) ? data[key(id)] : "auto";
}
let lease = null, globalSettings;
function cleanSettings(v) {
  if (v?.version!==1 || !modes.has(v.mode) || typeof v.paused!=="boolean" ||
      !KeyJayaShortcuts.validPair(v.wordKey,v.letterKey)) return null;
  return {version:1,mode:v.mode,paused:v.paused,wordKey:v.wordKey,letterKey:v.letterKey,spelling:v.spelling===true,contractions:v.contractions===true,italics:v.italics===true};
}
function sameFrame(a,b) {
  return a.tabId === b.tabId && a.frameId === b.frameId && a.documentId === b.documentId;
}
function release() {
  const old=lease; lease=null;
  if (!old) return;
  clearTimeout(old.timeout);
  try {old.port.postMessage({focused:false}); old.port.disconnect();} catch {}
}
function deadline(x) {
  clearTimeout(x.timeout);
  x.timeout=setTimeout(()=>{if (lease===x) release();},1600);
}
function heartbeat(s, focused, detected, effective) {
  const source={tabId:s.tab.id,frameId:s.frameId,documentId:s.documentId};
  if (!focused) {
    if (lease && sameFrame(lease,source)) release();
    return;
  }
  if (!lease || !sameFrame(lease,source)) {
    release();
    let port;
    try {port=chrome.runtime.connectNative("org.keyjaya.word_focus");} catch {return;}
    lease={...source,port};
    const x=lease;
    port.onDisconnect.addListener(()=>{
      void chrome.runtime.lastError;
      if (lease===x) {clearTimeout(x.timeout);lease=null;}
    });
    port.onMessage.addListener(m=>{
      if (lease!==x) return;
      if (m?.active===false) {release();return;}
      const clean=m?.active===true && cleanSettings(m.settings);
      if (clean && (JSON.stringify(clean)!==JSON.stringify(globalSettings) || !x.sentSettings)) {
        globalSettings=clean;x.sentSettings=true;
        chrome.tabs.sendMessage(x.tabId,{type:"keyjaya-global-settings",settings:clean}).catch(()=>{});
      }
    });
  }
  try {lease.port.postMessage({focused:true,detected:["balaram","unicode"].includes(detected) ? detected : "unknown",effective:["balaram","unicode","plain"].includes(effective) ? effective : "unknown"}); deadline(lease);} catch {release();}
}
chrome.tabs.onActivated.addListener(x=>{if (lease && x.tabId !== lease.tabId) release();});
chrome.tabs.onUpdated.addListener((id,change)=>{if (lease?.tabId===id && change.status === "loading") release();});
chrome.tabs.onRemoved.addListener(id=>{
  if (lease?.tabId===id) release();
  chrome.storage.session.remove(key(id)).catch(()=>{});
});
chrome.runtime.onMessage.addListener((msg,s,reply)=>{
  if (msg?.type==="keyjaya-worker-status" && fromUi(s)) {
    reply({worker:self.location.pathname.slice(1)});
    return false;
  }
  if (msg?.type==="keyjaya-word-ribbon-enabled" && fromEditor(s)) {
    // A sibling ribbon may wake the editor that requested its state. Only
    // that editor can validate the caret and request a native command.
    if (lease?.tabId===s.tab.id && lease.readRibbon && globalSettings?.italics && !globalSettings.paused) {
      chrome.tabs.sendMessage(lease.tabId,{type:"keyjaya-recheck-typing-style"},
        {frameId:lease.frameId,documentId:lease.documentId}).catch(()=>{});
    }
    return false;
  }
  if (msg?.type==="keyjaya-word-undo" && fromEditor(s)) {
    if (lease && sameFrame(lease,{tabId:s.tab.id,frameId:s.frameId,documentId:s.documentId}) &&
        lease.sentSettings && globalSettings && !globalSettings.paused &&
        ["select-word","extend-left","select-paragraph-start","trim-right","remove-selection","history"].includes(msg.command)) {
      try {lease.port.postMessage({command:"undo-"+msg.command});reply({ok:true});return false;} catch {}
    }
    reply({ok:false});return false;
  }
  if ((msg?.type==="keyjaya-word-format" || msg?.type==="keyjaya-read-word-italic") && fromEditor(s)) {
    const current=lease;
    const valid=current && sameFrame(current,{tabId:s.tab.id,frameId:s.frameId,documentId:s.documentId}) &&
      globalSettings?.italics && !globalSettings.paused;
    if (msg.type==="keyjaya-read-word-italic") {
      if (!valid) {reply({});return false;}
      current.readRibbon=true;
      chrome.tabs.sendMessage(s.tab.id,{type:"keyjaya-probe-ribbon"}).then(value=>
        reply(current===lease && typeof value?.pressed==="boolean" ? {pressed:value.pressed} : {}),()=>reply({}));
      return true;
    }
    if (valid && ["select-word","extend-left","italic","collapse-end"].includes(msg.command)) {
      try {lease.port.postMessage({command:msg.command});reply({ok:true});return false;} catch {}
    }
    reply({ok:false});return false;
  }
  if (msg?.type==="keyjaya-scripture" && fromEditor(s)) {
    const reference=msg.reference;
    if (typeof reference!=="string" || reference.length>160 ||
        !/^(?:BG|CC|CB|SB|ISO|BS|NOI)(?:(?:ADI|MADHYA|ANTYA)?[0-9][0-9.‑–-]*|INV)(?:VT|V|T)?R?$/i.test(reference)) {
      reply({ok:false});return false;
    }
    const styled=msg.autoItalics===true;
    chrome.runtime.sendNativeMessage("org.keyjaya.word_lookup",styled ? {styledReference:reference} : {reference}).then(result=>{
      if (styled) {
        const runs=result?.runs;
        let length=0;
        const valid=Array.isArray(runs) && runs.length>0 && runs.every(r=>Array.isArray(r) && r.length===2 &&
          typeof r[0]==="string" && r[0].length>0 && !r[0].includes("\0") &&
          typeof r[1]==="boolean" && (length+=r[0].length)<=200000);
        reply(valid ? {ok:true,runs} : {ok:false});
        return;
      }
      const passage=result?.passage;
      reply(typeof passage==="string" && passage.length>0 && passage.length<=200000 && !passage.includes("\0")
        ? {ok:true,passage} : {ok:false});
    },()=>reply({ok:false}));
    return true;
  }
  if (msg?.type==="keyjaya-passage-words" && fromEditor(s)) {
    const {source, destination, tokens} = msg;
    const styled=msg.autoItalics===true;
    const tokenPattern=/^[\p{L}\p{M}\p{N}]+(?:[‑–-][\p{L}\p{M}\p{N}]+)*$/u;
    if (!["unknown","unicode","balaram"].includes(source) || !["unicode","balaram","plain"].includes(destination) ||
        !Array.isArray(tokens) || !tokens.length || tokens.length>96 ||
        !tokens.every(t=>typeof t==="string" && t.length<=96 && tokenPattern.test(t))) {
      reply({ok:false});return false;
    }
    const validText=w=>typeof w==="string" && w.length>0 && w.length<=1024 && !/[\x00-\x1f]/.test(w);
    const key=styled ? "styledWords" : "words";
    chrome.runtime.sendNativeMessage("org.keyjaya.word_lookup",{[key]:[source,destination,...tokens]}).then(words=>{
      const valid=styled ? w=>Array.isArray(w) && w.length===2 && validText(w[0]) && typeof w[1]==="boolean" : validText;
      reply(Array.isArray(words) && words.length===tokens.length && words.every(valid) ? {ok:true,words} : {ok:false});
    },()=>reply({ok:false}));
    return true;
  }
  if (msg?.type==="keyjaya-word-candidates" && fromEditor(s)) {
    // The packaged content script requests a single ordinary Roman spelling.
    // Lookups use the same dictionary and ranking as the installed Fcitx addon.
    const token=msg.token;
    if (typeof token!=="string" || !token.length || token.length>96 || !/^(?:[a-z]+(?:[-‑–][a-z]+)*|(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:st|nd|rd|th)?)$/i.test(token) || /\s/.test(token)) {
      reply({ok:false});return false;
    }
    chrome.runtime.sendNativeMessage("org.keyjaya.word_lookup",{token}).then(result=>{
      const v=result?.candidates;
      const allowed = /^[0-9]/.test(token) ? /^[a-z]+(?:[ -][a-z]+)*$/ : /^[\p{L}\p{M}]+(?:[-‑–][\p{L}\p{M}]+)*$/u;
      if (!Array.isArray(v) || !v.every(x=>typeof x==="string" && x.length<=256 && !/[\r\n]/.test(x) && allowed.test(x))) {
        reply({ok:false});return;
      }
      reply({ok:true,candidates:v, ...(result.italic===true ? {italic:true,current:result.current===true} : {})});
    },()=>reply({ok:false}));
    return true;
  }
  if (msg?.type==="keyjaya-word-focus" && fromEditor(s) && typeof msg.focused==="boolean") {
    heartbeat(s,msg.focused,msg.detected,msg.effective); return false;
  }
  if (msg?.type==="keyjaya-frame-mode" && fromEditor(s)) {
    getMode(s.tab.id).then(mode=>reply({ok:true,mode,settings:globalSettings}),()=>reply({ok:false})); return true;
  }
  if (!fromUi(s) || !isTab(msg?.tabId) ||
      !["keyjaya-set-tab-mode","keyjaya-get-tab-mode"].includes(msg.type)) return false;
  (async()=>{
    // Ping a packaged, origin-matched content script. No tabs permission or URL
    // lookups are needed for either the popup or a standalone diagnostics tab.
    const id=msg.tabId, check=await chrome.tabs.sendMessage(id,{type:"keyjaya-word-probe"});
    if (!check?.supported) return {ok:false};
    if (msg.type==="keyjaya-get-tab-mode") return {ok:true,mode:await getMode(id)};
    if (!modes.has(msg.mode)) return {ok:false};
    if (msg.mode==="auto") await chrome.storage.session.remove(key(id));
    else await chrome.storage.session.set({[key(id)]:msg.mode});
    await chrome.tabs.sendMessage(id,{type:"keyjaya-mode-changed",mode:msg.mode});
    return {ok:true,mode:msg.mode};
  })().then(reply,()=>reply({ok:false}));
  return true;
});
