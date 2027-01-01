(() => {
  "use strict";
  if (location.hash === "#worker") {
    const report=document.getElementById("report");
    document.getElementById("modes").hidden=true;
    document.getElementById("refresh").hidden=true;
    const expected=chrome.runtime.getManifest().background.service_worker;
    const show=ready=>{
      document.title=ready ? "KeyJaya Word worker ready" : "KeyJaya Word worker needs reload";
      report.textContent=ready ? "KeyJaya for Word "+chrome.runtime.getManifest().version+" is running." :
        "Reload KeyJaya on the Chromium Extensions page.";
    };
    // During an upgrade the previous worker may still own the first message.
    // Check the running worker for a bounded interval as Chromium activates it.
    let remaining=16, done=false;
    function probe() {
      if (done) return;
      if (!remaining--) {done=true;show(false);return;}
      chrome.runtime.sendMessage({type:"keyjaya-worker-status"}).then(reply=>{
        if (!done && reply?.worker===expected) {done=true;show(true);}
      },()=>{});
      setTimeout(probe,500);
    }
    probe();
    return;
  }
  if (location.hash === "#reload") {
    // This local action only restarts the unpacked extension. Open documents
    // retain their current pages. A restored settings page must not loop.
    if (location.protocol !== "chrome-extension:" || location.hostname !== chrome.runtime.id ||
        location.pathname !== "/diagnostics.html") return;
    const report=document.getElementById("report"), refresh=document.getElementById("refresh");
    document.getElementById("modes").hidden=true;
    refresh.hidden=true;
    document.title="KeyJaya extension reload";
    try {
      if (sessionStorage.getItem("keyjaya-reload-issued") === "yes") {
        report.textContent="The KeyJaya extension reload was already requested in this window.";
        return;
      }
      sessionStorage.setItem("keyjaya-reload-issued","yes");
      report.textContent="Reloading the KeyJaya extension. Word documents stay open.";
      setTimeout(()=>chrome.runtime.reload(),250);
    } catch {
      report.textContent="Reload is unavailable here. Open the Extensions page to reload KeyJaya.";
    }
    return;
  }
  const undoInspect=location.hash==="#undo";
  const inspect = location.hash === "#inspect" || undoInspect;
  const report = document.getElementById("report"), refresh = document.getElementById("refresh");
  const prefix = "KeyJaya inspect | ";
  const modes = new Map([["auto","Auto"],["balaram","Legacy"],["unicode","Unicode"],["plain","No diacritics"]]);
  const buttons = new Map([...modes.keys()].map(key=>[key,document.getElementById(key)]));
  const fieldset=document.getElementById("modes"), setting=document.getElementById("setting");
  const fonts = new Map([["Balaram legacy","balaram"],["Unicode","unicode"],["Unknown","unknown"]]);
  const keys = new Map([["Custom word shortcut","custom-word"],["Custom letter shortcut","custom-letter"],["Backtick","backtick"],["Left Ctrl down","ctrl-down"],["Left Ctrl tap","ctrl-tap"],["Right Ctrl down","right-ctrl-down"],["Right Ctrl tap","right-ctrl-tap"],["F8","f8"],["None","none"]]);
  const results = new Map([["Converted","converted"],["Italicized","italicized"],["Word confirmed italics","word-confirmed-italics"],
    ["Word did not accept italics","italics-rejected"],["Word did not confirm the styled edit","italics-unconfirmed"],
    ["Restored original formatting","style-restored"],["Restored original text","restored"],
    ["Sent undo to Word","undo-sent"],["Use Word’s Ctrl+Z to undo","undo-unavailable"],
    ["No conversion attempted","idle"],["Word did not confirm the final caret","unconfirmed-caret"],
    ["Word did not accept the edit","rejected"],["No unambiguous document font","ambiguous-font"],
    ...["Paused","Waiting for tab setting","No unambiguous collapsed caret","Caret outside supported Word text",
       "No short trigger at caret","No word at caret","Token crosses a formatting run","No letter before caret",
       "No matching short trigger","No matching word","Dictionary unavailable",
       "Converting selected passage","Passage converted","Sent passage to Word","Word kept the converted passage","Word did not keep the full passage","Word did not confirm the highlighted range","Word did not confirm the passage edit","Unsupported passage selection","Selected passage changed",
       "Selection moved","Selection already matches","Passage dictionary unavailable","Word declined the edit",
       "No matching letter cycle","Target changed before insertion","Word changed the replacement selection",
       "Word moved the target during Ctrl","Word did not confirm the converted word","Word did not select the converted word",
       "Word did not select the scripture text",
       "Word did not confirm its italic command","Word did not restore the typing style","Word retained mixed formatting"].map(message=>[message,message.toLowerCase().replaceAll(" ","-")])]);
  const focusKinds = new Set(["EditContext","contenteditable","form input","canvas","child frame","other"]);
  const caretKinds = new Set(["outside editor","selection","paragraph marker","hidden or read-only",
    "embedded control or link","outside paragraph","element boundary","normal text run","other text run","plain paragraph"]);
  const typingReports=new Set(["checking","ribbon-off","ribbon-on","ribbon-unavailable","boundary-unconfirmed",
    "caret-italic","shortcut-delivered","shortcut-unconfirmed","ribbon-command","continuation-upright","continuation-restored","continuation-unconfirmed",
    "continuation-caret-unconfirmed","continuation-selection-key-unconfirmed","continuation-selection-unconfirmed",
    "continuation-format-key-unconfirmed","continuation-style-unconfirmed","continuation-collapse-unconfirmed"]);
  const safeValue = (map,value,fallback) => map.has(value) ? value : fallback;
  let scan, target=null, selected=null, revision=0, loading=false, failure=false;

  const passageSources=new Map([["page","Word’s highlighted page text"],["clipboard","Word’s selection view"],
    ["editor","highlighted text in the editing area"]]);
  const checkPhases=new Set(["not-checked","watching","redrawn","no-redraw","interrupted","unavailable","no-text-changes"]);
  function safePassage(value) {
    if (!value || !checkPhases.has(value.phase)) return null;
    const {selected,changed,initial,matched,original,phase}=value;
    const count=n=>Number.isSafeInteger(n) && n>=0;
    if ((selected!==null && !count(selected)) || !count(changed) ||
        ![initial,matched,original].every(n=>n===null || count(n) && n<=changed) ||
        (matched!==null && original!==null && matched+original>changed)) return null;
    const result={selected,changed,initial,matched,original,phase};
    if (["missing-anchor","paste-unacknowledged","armed","focus-or-input-change","intervening-gesture","intervening-input","different-passage","native-undo"].includes(value.undoState)) result.undoState=value.undoState;
    if (passageSources.has(value.source)) result.source=value.source;
    const {pageCount,pageMatched}=value;
    if (count(pageCount) && pageCount>0 && pageCount<=changed &&
        (pageMatched===null || (count(pageMatched) && pageMatched<=pageCount))) {
      result.pageCount=pageCount;result.pageMatched=pageMatched;
    }
    return result;
  }
  function describePassage(c) {
    if (!c) return "";
    const selected=c.selected===null ? "Selection size unavailable." :
      `KeyJaya saw ${c.selected} selected paragraph${c.selected===1 ? "" : "s"}${c.source ? " from "+passageSources.get(c.source) : ""}.`;
    if (c.phase==="not-checked") return selected;
    if (c.phase==="no-text-changes") return selected+" No paragraph needed a text change.";
    const observed=n=>n===null ? "could not locate the passage" : `${n} of ${c.changed} matched the expected text`;
    const start=selected+" Immediately after insertion, "+observed(c.initial)+".";
    if (c.phase==="watching") return start+" Checking for an editor redraw…";
    if (c.phase==="interrupted") return start+" Another edit interrupted the check.";
    if (c.phase==="unavailable") return selected+" The edited paragraphs could not be identified.";
    const redraw=c.phase==="redrawn" ? "After the editor redrew, " : "No text redraw was observed. At the final check, ";
    return start+" "+redraw+observed(c.matched)+"."+
      (c.original ? ` ${c.original} showed the original text.` : "")+
      (c.pageCount ? c.pageMatched===null ? " Word’s separate page view could no longer be located." :
        ` Word’s separate page view matched in ${c.pageMatched} of ${c.pageCount} paragraphs.` : "");
  }
  function passageTitle(c) {
    if (!c) return [];
    const value=n=>n===null ? "unknown" : n;
    return [...(undoInspect && c.undoState ? ["undo-"+c.undoState] : []),...(c.source ? [c.source+"-selection"] : []),`selected-${value(c.selected)}`,`changed-${c.changed}`,`immediate-${value(c.initial)}`,
            `${c.phase}-${value(c.matched)}`,`original-${value(c.original)}`,
            ...(c.pageCount ? [`page-${value(c.pageMatched)}-of-${c.pageCount}`] : [])];
  }
  function safe(s) {
    // Only our own content script can respond. Still reduce every field to a
    // flag or known literal before any of it reaches the page or window title.
    const passageCheck=safePassage(s.passageCheck);
    let last=safeValue(results,s.last,"No conversion attempted"), handled=s.handled===true;
    if ((last==="Sent passage to Word" || last==="Word declined the edit") &&
        ["redrawn","no-redraw"].includes(passageCheck?.phase) && passageCheck.pageCount &&
        passageCheck.pageMatched!==null) {
      if (passageCheck.pageMatched===passageCheck.changed) {
        last="Word kept the converted passage";handled=true;
      } else if (last==="Sent passage to Word" && passageCheck.pageMatched<passageCheck.pageCount) {
        last="Word did not keep the full passage";handled=false;
      }
    }
    return {
      passageCheck,
      found:s.found===true, editable:s.editable===true, runs:s.runs===true,
      inEditor:s.inEditor===true, markedRun:s.markedRun===true, editContext:s.editContext===true,
      canEdit:s.canEdit===true, handled, mode:safeValue(modes,s.mode,"auto"),
      editorial:["on","off"].includes(s.editorial) ? s.editorial : "pending",
      wordCaret:caretKinds.has(s.wordCaret) ? s.wordCaret : "",
      typingReport:typingReports.has(s.typingReport) ? s.typingReport : "",
      paused:s.paused===true,globalMode:safeValue(modes,s.globalMode,"auto"),
      focusKind:focusKinds.has(s.focusKind) ? s.focusKind : "other",
      font:safeValue(fonts,s.font,"Unknown"), gesture:safeValue(keys,s.gesture,"None"),
      last
    };
  }
  function score(s) {
    // Favor the frame which received the gesture over unfocused document
    // previews. Container frames often answer first with no active editor.
    return Number(s.passageCheck?.selected>0) + Number(s.found)*256 + Number(s.inEditor)*128 + Number(s.gesture!=="None")*64 +
           Number(s.markedRun)*32 + Number(s.editContext)*16 + Number(s.editable && s.runs)*8 +
           Number(s.focusKind!=="other" && s.focusKind!=="child frame")*4;
  }
  const supported = s => s.editable && (s.runs || s.canEdit) && !s.editContext;
  function describe(s) {
    return (supported(s) ? "Editable Word text runs found. " : "The Word surface has no supported editable text runs. ") +
      (s.markedRun ? "Caret in a Word text run. " : s.canEdit ? "Caret in an editable Word paragraph. " :
        s.inEditor ? "Caret outside a formatted text run. " : "Caret unavailable. ") +
      "Word italics: " + s.editorial + ". Focused control: " + s.focusKind + ". " + (s.editContext ? "EditContext is active. " : "") +
      (s.paused ? "KeyJaya is paused from the tray. " : "")+(s.globalMode !== "auto" ? "Tray override "+modes.get(s.globalMode)+" takes precedence. " : "") + "Detected font encoding: " + s.font + ". Selected mode: "+modes.get(s.mode)+". Last key: " + s.gesture +
      ". KeyJaya handled the last key: "+(s.handled ? "yes" : "no")+". "+s.last+"."+
      (s.wordCaret ? " Caret at word shortcut: "+s.wordCaret+"." : "")+
      (s.passageCheck ? "\n"+describePassage(s.passageCheck) : "");
  }
  async function sendMode(type,mode) {
    const tabId=target, ticket=++revision;
    loading=true; failure=false; drawControls();
    try {
      const msg=mode ? {type,tabId,mode} : {type,tabId};
      const reply=await chrome.runtime.sendMessage(msg);
      if (ticket!==revision || target!==tabId) return;
      selected=reply?.ok===true && modes.has(reply.mode) ? reply.mode : null;
      failure=!selected;
    } catch (_) {
      if (ticket!==revision || target!==tabId) return;
      failure=true; selected=null;
    }
    loading=false;
    drawControls();
    if (mode && selected) requestStatus(scan,tabId);
  }
  function drawControls() {
    fieldset.disabled=target===null || loading || failure;
    for (const [key,button] of buttons) button.setAttribute("aria-pressed",String(selected===key));
    if (target===null) setting.textContent = scan.groups.size>1 ?
      "More than one tab responded. Open KeyJaya from the Extensions menu in the Word tab you want to change." :
      "Open a Word document to choose its encoding.";
    else if (failure) setting.textContent="The tab setting is unavailable. Reload the updated KeyJaya extension and the Word document, then check again.";
    else if (loading) setting.textContent="Checking the tab setting…";
    else {
      const frames=[...(scan.groups.get(target)?.values() || [])];
      const available=frames.some(s=>s.found && !s.editContext && s.canEdit);
      setting.textContent = modes.get(selected)+" is selected for this tab. "+
        (selected==="auto" ? "KeyJaya uses the font on the text run." : selected==="plain" ?
          "Short triggers expand without diacritics." : selected==="balaram" ?
          "Use this for legacy ScaGoudy." : "Use this for a Unicode font.")+
        (available ? "" : " No supported editable text is confirmed. This setting cannot convert text on an inaccessible surface.");
    }
  }
  function controls() {
    // In inspect mode require a single responding tab, including opaque
    // frames. Never use the last/first responder to choose between documents.
    const next = scan.groups.size===1 && (!inspect || scan.settled) ? scan.groups.keys().next().value : null;
    if (next!==target) {
      ++revision; target=next; selected=null; failure=false; loading=false;
      if (target!==null) { sendMode("keyjaya-get-tab-mode"); return; }
    }
    drawControls();
  }
  for (const [mode,button] of buttons) button.addEventListener("click",()=>{
    if (!fieldset.disabled && target!==null) sendMode("keyjaya-set-tab-mode",mode);
  });
  function render(waiting) {
    controls();
    const editorTabs=[], kinds=new Set(), keysSeen=new Set(), replies=scan.groups.size;
    for (const frames of scan.groups.values()) {
      let best=null;
      for (const s of frames.values()) {
        kinds.add(s.focusKind);
        if (s.gesture!=="None") keysSeen.add(s.gesture);
        if ((s.found || s.passageCheck?.selected>0) && (!best || score(s)>score(best))) best=s;
      }
      if (best) editorTabs.push(best);
    }
    const title = status => { if (inspect) document.title=prefix+status; };
    if (!editorTabs.length) {
      if (!replies && waiting) {
        report.textContent="Checking the Word editor…"; title("checking"); return;
      }
      const controls=[...kinds].sort().join(", ");
      report.textContent = replies ? "No supported Word document editing surface found. Focused controls: "+controls+"."+
        (keysSeen.size ? " Observed keys: "+[...keysSeen].sort().join(", ")+"." : " No gesture observed.") :
        "No Word frame responded. Open or reload a supported Word web document, then check again.";
      title(replies ? "no-editor | "+[...kinds].sort().map(k=>k.toLowerCase().replace(" ","-")).join("+") : "no-reply");
      return;
    }
    if (editorTabs.length===1) {
      const s=editorTabs[0];
      report.textContent=describe(s);
      title([s.editContext ? "editcontext" : supported(s) ? "editable" : "unsupported",
        s.focusKind.toLowerCase().replace(" ","-"), s.markedRun ? "run" : s.canEdit ? "paragraph" : s.inEditor ? "outside-run" : "no-caret",
        "mode-"+s.mode,fonts.get(s.font),keys.get(s.gesture),s.handled ? "handled" : "unhandled",results.get(s.last),
        ...(s.typingReport ? [s.typingReport] : []),...passageTitle(s.passageCheck)].join(" | "));
    } else {
      const groups=new Map();
      for (const s of editorTabs) {
        const text=describe(s); groups.set(text,(groups.get(text)||0)+1);
      }
      report.textContent=editorTabs.length+" Word tabs reported document editors. Results are grouped without identifying the tabs.\n\n"+
        [...groups.keys()].sort().map(text=>groups.get(text)+" × "+text).join("\n\n");
      title("multiple-editors");
    }
  }
  chrome.runtime.onMessage.addListener((s,sender)=>{
    if (!scan || sender.id!==chrome.runtime.id || s?.type!=="keyjaya-status" ||
        s.nonce!==scan.nonce || !scan.ids.has(sender.tab?.id) || !Number.isInteger(sender.frameId)) return;
    const id=sender.tab.id;
    if (!scan.groups.has(id)) scan.groups.set(id,new Map());
    const status=safe(s);
    scan.groups.get(id).set(sender.frameId,status);
    if (status.passageCheck?.phase==="watching" && !scan.rechecks.has(id)) {
      const current=scan;
      current.rechecks.add(id);
      setTimeout(()=>{if (scan===current) requestStatus(current,id);},3200);
    }
    render(false);
  });
  function requestStatus(current,id) {
    chrome.tabs.sendMessage(id,{type:"keyjaya-diagnostics",nonce:current.nonce}).catch(()=>{});
  }
  async function check() {
    const current = {nonce:crypto.randomUUID(),ids:new Set(),groups:new Map(),rechecks:new Set(),settled:false};
    scan=current;
    render(true);
    try {
      // Inspect is an explicit local extension page. Never use URLs, titles,
      // browsing history or tab text, even where the browser might supply them.
      const tabs=await chrome.tabs.query(inspect ? {} : {active:true,currentWindow:true});
      if (scan!==current) return;
      for (const {id} of tabs) if (Number.isInteger(id)) current.ids.add(id);
      for (const id of current.ids) {
        requestStatus(current,id);
      }
    } catch (_) { /* No usable tab in this window. */ }
    // Show an empty result after quiet time. Seeded tabs can still reply at
    // any point while this page is open, including after being backgrounded.
    setTimeout(()=>{ if (scan===current) { current.settled=true; render(false); } },1200);
  }
  refresh.addEventListener("click",check);
  check();
})();
