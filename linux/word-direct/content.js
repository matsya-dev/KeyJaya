// Word web builds with a DOM editing surface expose the caret and the document's
// text runs inside the active native contenteditable. Never edit a canvas mirror,
// a hidden IME proxy, a toolbar, or the system clipboard.
(() => {
  "use strict";
  const enc = globalThis.KeyJayaEncoding;
  const selector = "#WACViewPanel_EditingElement,[contenteditable=true].WACEditing.EditingSurfaceBody";
  const tokenChar = /[\p{L}\p{M}\p{N}_-]/u;
  const maxToken = 96;
  const tapMs = 500;
  let pending = null, lookup = null, undo = null, heldShortcut = null, composing = false, otherCtrlHeld = false;
  let last = "No conversion attempted", lastFont = "Unknown", gestureSeen = "None";
  let wordCaret = "";

  const modes = new Set(["auto","unicode","balaram","plain"]);
  let mode = "auto", modeReady = false, modeRevision = 0, lastHandled = false, stopRepair = null;
  let receivedSettings=false;
  let formatJob=null, expectedFormatKey=null, nextTypingStyle=null;
  const writerModifiers=new Set();
  let uprightGuard=null, continuation=null, fastTyping=null, typingReport="";
  let globalSettings={version:1,mode:"auto",paused:false,wordKey:"ControlLeft",letterKey:"Backquote"};
  const effectiveMode=()=>globalSettings.mode === "auto" ? mode : globalSettings.mode;
  const shortcuts=globalThis.KeyJayaShortcuts;
  const tapWord=()=>shortcuts.ctrlTap(globalSettings.wordKey);
  const ctrlName=()=>globalSettings.wordKey === "ControlLeft" ? "Left Ctrl" : "Right Ctrl";
  const otherCtrl=()=>!tapWord() ? null : globalSettings.wordKey === "ControlLeft" ? "ControlRight" : "ControlLeft";
  const letterMatch=e=>shortcuts.binding(e)===globalSettings.letterKey;
  const wordMatch=e=>shortcuts.binding(e)===globalSettings.wordKey;
  const letterName=()=>globalSettings.letterKey==="Backquote" ? "Backtick" : globalSettings.letterKey==="F8" ? "F8" : "Custom letter shortcut";
  let triggerPort = null, personal = new Map(), retryTriggersAt = 0;
  function watchTriggers() {
    if (triggerPort || performance.now() < retryTriggersAt) return;
    const port = chrome.runtime.connect({name:"keyjaya-personal-triggers"});
    triggerPort = port;
    port.onMessage.addListener(message => {
      if (triggerPort === port && Array.isArray(message?.triggers)) personal = new Map(message.triggers);
    });
    port.onDisconnect.addListener(() => {
      void chrome.runtime.lastError;
      if (triggerPort !== port) return;
      triggerPort = null; retryTriggersAt = performance.now() + 2500;
    });
  }
  function shortTrigger(key, encoding) {
    return personal.has(key) ? enc.encode(personal.get(key), encoding) : enc.shortTrigger(key, encoding);
  }
  function setGlobal(cfg) {
    if (cfg?.version!==1 || !modes.has(cfg.mode) || typeof cfg.paused!=="boolean" ||
        !shortcuts.validPair(cfg.wordKey,cfg.letterKey)) return;
    const next={version:1,mode:cfg.mode,paused:cfg.paused,wordKey:cfg.wordKey,letterKey:cfg.letterKey,spelling:cfg.spelling===true,contractions:cfg.contractions===true,italics:cfg.italics===true};
    if (Object.keys(next).some(k=>next[k]!==globalSettings[k])) {cancel();otherCtrlHeld=false;}
    receivedSettings=typeof cfg.italics==="boolean";globalSettings=next;scheduleLease();
  }
  function invalidateRepair() { if (stopRepair) stopRepair(); }
  function selectMode(value) {
    if (!modes.has(value)) return;
    if (mode !== value) cancel();
    mode = value; modeReady = true; modeRevision++;
    scheduleLease();
  }
  const parent = node => node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement;
  const hasOtherMod = e => e.altKey || e.metaKey || e.shiftKey || e.getModifierState("AltGraph");
  function editingRoot(node) {
    const root = parent(node)?.closest(selector);
    if (!root?.isContentEditable || root.id.endsWith("_ClipboardElement") || root.getAttribute("aria-readonly") === "true" ||
        !root.contains(document.activeElement) || !document.hasFocus() ||
        (root.editContext || document.activeElement?.editContext)) return null;
    // Some Word builds have an unrelated nested edit control inside the view.
    if (parent(node)?.closest('input,textarea,button,[role=toolbar],[contenteditable=false]')) return null;
    return root;
  }

  function edgeLeaf(node, end) {
    while (node?.nodeType === Node.ELEMENT_NODE) {
      if (!node.childNodes.length || node.matches("br,.EOP,canvas,[contenteditable=false]")) return null;
      node = end ? node.lastChild : node.firstChild;
    }
    return node?.nodeType === Node.TEXT_NODE ? node : null;
  }
  function displayCaret(root) {
    const selection = document.getSelection();
    if (!selection || selection.rangeCount !== 1 || !selection.isCollapsed || !selection.anchorNode ||
        !root.contains(selection.anchorNode)) return null;
    const node = selection.anchorNode, at = selection.anchorOffset;
    // Word can put the logical end-of-paragraph caret inside its marker.
    // Only map an empty/formatting position immediately after a real run.
    const marker=parent(node)?.closest(".EOP");
    if (marker && root.contains(marker)) {
      const paragraph=marker.parentElement;
      if (!paragraph?.matches(".Paragraph,p") || marker.nextSibling ||
          marker.closest('[hidden],[inert],[contenteditable=false]') ||
          !(at===0 || (node.nodeType===Node.TEXT_NODE && at<=2 &&
             /^[\s\u200b\ufeff]*$/u.test(node.substringData(0,at))))) return null;
      const previous=edgeLeaf(marker.previousSibling,true);
      const spot=previous && textSpot(root,previous);
      return spot?.paragraph===paragraph && spot.run.matches(".TextRun") ?
        {node:previous,at:previous.length} : null;
    }
    if (node.nodeType === Node.TEXT_NODE) return {node, at};
    // Positions on the editor between paragraphs have no typing affinity.
    // A boundary shared by two differently formatted runs is ambiguous too.
    const paragraph = node.closest?.(".Paragraph,p");
    if (!paragraph || !root.contains(paragraph)) return null;
    const left = node.childNodes[at-1], right = node.childNodes[at];
    const before = edgeLeaf(left, true), after = edgeLeaf(right, false);
    if (before && after) {
      const a = textSpot(root,before), b = textSpot(root,after);
      if (a?.paragraph===paragraph && b?.paragraph===paragraph && /^[\u200b\ufeff]*$/u.test(after.data)) {
        return {node:before,at:before.length};
      }
      if (!a || !b || a.paragraph !== paragraph || b.paragraph !== paragraph ||
          a.normal !== b.normal || before.parentElement !== after.parentElement) return null;
    }
    if (before) return {node:before, at:before.length};
    if (after) return {node:after, at:0};
    return null;
  }
  // A freshly typed italic word can end at a separate insertion span. Word
  // puts the DOM caret on an empty string or a zero-width marker there.
  // Resolve only the immediately preceding text in this paragraph.
  function rawCaret(root) {
    const pos=displayCaret(root), sel=document.getSelection();
    if (!sel?.isCollapsed || !root.contains(sel.focusNode)) return null;
    const el=parent(sel.focusNode), p=el?.closest(".Paragraph,p");
    if (!p || el.closest('[contenteditable=false],a[href],del,button,[hidden],[inert]')) return pos;
    let node=pos?.node || sel.focusNode;
    if (pos) {
      if (!textSpot(root,node) && !el.closest(".EOP")) return pos;
      let at=pos.at;
      while (at && /[\u200b\ufeff]/u.test(node.data[at-1])) at--;
      if (at || tokenChar.test(node.data[at] || "")) return at===pos.at ? pos : {node,at};
    } else if (node.nodeType!==Node.ELEMENT_NODE || node.childNodes.length ||
               !node.matches("span,b,strong,i,em,u")) return null;
    while (node && node!==p) {
      if (!node.previousSibling) {node=node.parentNode;continue;}
      node=node.previousSibling;
      while (node.nodeType===Node.ELEMENT_NODE) {
        if (!node.matches("span,b,strong,i,em,u") ||
            node.matches('.EOP,.Padding,[hidden],[inert],[contenteditable=false],[aria-hidden=true]')) return pos;
        if (!node.lastChild) break;
        node=node.lastChild;
      }
      if (node.nodeType!==Node.TEXT_NODE) continue;
      const end=node.length-(node.data.match(/[\u200b\ufeff]+$/u)?.[0].length || 0);
      if (!end) continue;
      return tokenChar.test(node.data[end-1]) && textSpot(root,node) ? {node,at:end} : pos;
    }
    return pos;
  }
  function textSpot(root, node, allowPlain=effectiveMode() !== "auto") {
    const el = node?.parentElement;
    const run = el?.closest(".TextRun");
    if (!el?.isContentEditable || !root.contains(el) ||
        el.closest(".EOP,.Padding,[hidden],[inert],[aria-hidden=true],[contenteditable=false],del,a[href],button,input,textarea,select,canvas,[role=toolbar],[role=dialog],[role=menu],[role=button],[role=searchbox],[role=combobox]")) return null;
    const paragraph = el.closest(".Paragraph,p");
    if (!paragraph || !root.contains(paragraph)) return null;
    if (run && paragraph.contains(run)) {
      const normal=el.closest(".NormalTextRun");
      if (normal && run.contains(normal)) return {run,normal,paragraph};
      // During proofing Word may leave the editable text directly in TextRun.
      // An annotation child has its own semantics and is never a plain run.
      let leaf=el;
      while (leaf!==run && (leaf.matches("b,strong,i,em,u,span.SpellingErrorV2Themed,span.ContextualSpellingAndGrammarErrorV2Themed")) &&
             !leaf.matches("[role],[tabindex],[contenteditable]")) leaf=leaf.parentElement;
      if (leaf===run) return {run,normal:run,paragraph};
    }
    // Explicit encoding can also work with a native Word paragraph lacking
    // Word's styled span wrappers. Never use an annotation, nested editor or
    // an unrelated textbox (even if its HTML is nested in the editor).
    const textbox=el.closest("[role=textbox]");
    if (!allowPlain || (textbox && textbox !== root) || el.closest("[contenteditable]") !== root || el.closest(".TextRun,.NormalTextRun")) return null;
    for (let n=el;n && n!==paragraph;n=n.parentElement)
      if (!n.matches("span,font[face],b,strong,i,em,u") || n.hasAttribute("role") || n.hasAttribute("tabindex")) return null;
    return {run:paragraph,normal:el,paragraph};
  }

  function caretDescription(root) {
    const s=document.getSelection(), node=s?.anchorNode, el=parent(node);
    if (!node || !root.contains(node)) return "outside editor";
    if (!s.isCollapsed) return "selection";
    if (el.closest(".EOP,.Padding")) return "paragraph marker";
    if (el.closest('[hidden],[inert],[aria-hidden=true],[contenteditable=false]')) return "hidden or read-only";
    if (el.closest('del,a[href],button,input,textarea,select,canvas,[role=toolbar],[role=dialog],[role=menu],[role=button],[role=searchbox],[role=combobox]')) return "embedded control or link";
    if (!el.closest(".Paragraph,p")) return "outside paragraph";
    if (node.nodeType!==Node.TEXT_NODE) return "element boundary";
    if (el.closest(".NormalTextRun")) return "normal text run";
    return el.closest(".TextRun") ? "other text run" : "plain paragraph";
  }

  // Find a literal font on this run, with the same Microsoft fallback names
  // used in the rich Word clipboard. WordVisi is a formatting-mark face.
  function familyOf(run,node) {
    let element = node.parentElement, explicit = false;
    while (element) {
      if (element.style.fontFamily) { explicit = true; break; }
      if (element === run) break;
      element = element.parentElement;
    }
    const family = getComputedStyle(node.parentElement).fontFamily;
    if (!family || /[\\;]/.test(family) ||
        (!explicit && family === getComputedStyle(run.parentElement).fontFamily)) return null;
    const names = family.split(",").map(s => s.trim().replace(/^(['"])(.*)\1$/, "$2").trim());
    while (/^WordVisi(?:Pilcrow)?_MSFontService$/i.test(names[0] || "")) names.shift();
    if (!names[0] || !/^[\p{L}\p{N} @._-]{1,100}$/u.test(names[0]) ||
        /^(?:inherit|initial|unset|serif|sans-serif|monospace|system-ui|fantasy|cursive|emoji|math|ui-.+|WordVisi.*)$/i.test(names[0])) return null;
    const strip = s => s.replace(/_(?:EmbeddedFont|MSFontService)$/i,"");
    const first = strip(names[0]), mode = enc.resolveFont(first);
    if (!mode) return null;
    // A different visible legacy face later in an unknown font stack is
    // ambiguous. Do not silently treat a Word compatibility face as Unicode.
    if (mode === "unicode" && names.slice(1).some(n => enc.resolveFont(strip(n)) === "balaram")) return null;
    return {first,mode};
  }

  // Check the nearest text across span boundaries without copying the entire
  // paragraph. If a token crosses a formatting boundary, leave it alone.
  function adjacent(node, paragraph, direction) {
    const forward = direction > 0;
    let n = node;
    while (n && n !== paragraph) {
      let sibling = forward ? n.nextSibling : n.previousSibling;
      if (!sibling) { n = n.parentNode; continue; }
      while (sibling.nodeType === Node.ELEMENT_NODE) {
        if (sibling.matches("br,.EOP,.Padding")) return "";
        if (sibling.matches("canvas,[contenteditable=false]")) return "_";
        const child = forward ? sibling.firstChild : sibling.lastChild;
        if (!child) break;
        sibling = child;
      }
      if (sibling.nodeType === Node.TEXT_NODE && sibling.length)
        return forward ? [...sibling.substringData(0,2)][0] : [...sibling.substringData(Math.max(0,sibling.length-2),2)].at(-1);
      n = sibling;
    }
    return "";
  }

  function chosenFont(spot,node) {
    const selected=effectiveMode();
    if (selected === "auto") return familyOf(spot.run,node);
    return {first:"forced/" + selected,mode:selected};
  }
  // A proofing span can split a reference at either side of its period.
  // Resolve the complete token before considering abbreviations and numbers.
  function referenceAt(node,at,paragraph) {
    const chars=/[\p{L}\p{M}\p{N}_.‑–-]/u;
    const left=s=>s.match(/[\p{L}\p{M}\p{N}_.‑–-]*$/u)[0];
    const right=s=>s.match(/^[\p{L}\p{M}\p{N}_.‑–-]*/u)[0];
    let before=left(node.substringData(Math.max(0,at-maxToken),Math.min(at,maxToken)));
    let after=right(node.substringData(at,maxToken));
    let offset;
    if ((before.length===at && chars.test(adjacent(node,paragraph,-1))) ||
        (at+after.length===node.length && chars.test(adjacent(node,paragraph,1)))) {
      offset=offsetIn(paragraph,node,at);
      const body=paragraph.textContent;
      before=left(body.slice(Math.max(0,offset-maxToken),offset));
      after=right(body.slice(offset,offset+maxToken));
    }
    const original=(before+after).replace(/\.+$/u,"");
    if (!/^(?:bg|cc|cb|sb|iso|bs|noi)(?:[\d.]|inv|adi\d|madhya\d|antya\d)/i.test(original)) return null;
    return {original, before:before.length, offset:(offset ?? offsetIn(paragraph,node,at))-before.length};
  }
  function candidate(root,kind) {
    function decline(message) {last=message;return null;}
    if (!modeReady) return decline("Waiting for tab setting");
    const previous=kind==="word" && undo?.cycle && ownedCaret(undo,root);
    const pos = previous || rawCaret(root);
    if (!pos) return decline("No unambiguous collapsed caret");
    let {node,at} = pos;
    const spot = textSpot(root,node);
    if (!spot) return decline("Caret outside supported Word text");
    const font = chosenFont(spot,node);
    if (!font) return decline("No unambiguous document font");
    lastFont = font.mode === "balaram" ? "Balaram legacy" : "Unicode";
    // Only continue a cycle at the end of our exact previous replacement.
    // Its spelling may contain literal Balaram letters that are ambiguous in
    // isolation. Keep the candidates alongside the edit, in this frame only.
    if (previous) {
      const begin=undo.anchor ? at : at-undo.output.length, cycle=undo.cycle;
      return {root,at,begin,end:at,original:undo.output,output:cycle.forms[cycle.next],
        anchor:undo.anchor,cycle,kind,font:font.first,encoding:font.mode,...landmark(root,node,spot.paragraph,begin,at)};
    }
    let begin = at, end = at, anchor=null, joined=null;
    if (kind === "word") {
      const ref=referenceAt(node,at,spot.paragraph);
      if (ref) {
        const original=ref.original;
        const localLookup=globalSettings.italics || !/^BG/i.test(original);
        const output=localLookup ? null : enc.scripture(original,font.mode);
        if ((!output && !localLookup) || ref.before>original.length) return decline("Unsupported scripture reference");
        anchor=wordAnchor({root,font:font.first,original},spot.paragraph,ref.offset);
        anchor.passage=localLookup || output.includes("\u2028\u2028");
        if (anchor.passage) {
          anchor.paraId=spot.paragraph.getAttribute("paraid");
          anchor.paraEid=spot.paragraph.getAttribute("paraeid");
        }
        const span=locateWord(anchor,original);
        if (!span || !uniformWordStyle(span.nodes)) return decline("Reference crosses a formatting run");
        begin=Math.max(0,at-ref.before);
        end=Math.min(node.length,at+original.length-ref.before);
        return {root,at,begin,end,original,output,anchor,scriptureLookup:localLookup,font:font.first,encoding:font.mode,kind,
          ...landmark(root,node,spot.paragraph,begin,end)};
      }
      // Numeric tokens need both flanks: never turn one side of a decimal,
      // date, negative value, or product identifier into English.
      const windowStart = Math.max(0, at-maxToken-1);
      const before = node.substringData(windowStart, at-windowStart);
      const after = node.substringData(at,maxToken+1);
      const numericLeft = before.match(/[^\s()[\]{}"“”‘’'!?;]*$/u)[0];
      const numericRight = after.match(/^[^\s()[\]{}"“”‘’'!?;]*/u)[0];
      const whole = (numericLeft+numericRight).replace(/[.,:]+$/u,"");
      const number = /^(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:st|nd|rd|th)?$/.test(whole)
        && numericLeft.length<=whole.length;
      let left = before.match(/[\p{L}\p{M}\p{N}_‑–-]+$/u)?.[0] || "";
      let right = after.match(/^[\p{L}\p{M}\p{N}_‑–-]+/u)?.[0] || "";
      if (number) { left=numericLeft; right=whole.slice(left.length); }
      else if ((/^[0-9]/.test(left+right) || /^[0-9]/.test(whole)) && shortTrigger(left+right,font.mode)===null) return decline("Unsupported number");
      else if (/[-‑–]/.test(left+right) && (right || !/^[a-z]+(?:[-‑–][a-z]+)+$/i.test(left+right))) {
        const prefix=left.split(/[-‑–]/).at(-1);
        left=prefix; right=right.split(/[-‑–]/)[0];
      }
      if ((!left && !right) || left.length+right.length>maxToken) return decline("No word at caret");
      begin -= left.length; end += right.length;
      if ((begin === 0 && tokenChar.test(adjacent(node,spot.paragraph,-1))) ||
          (end === node.length && tokenChar.test(adjacent(node,spot.paragraph,1)))) {
        const offset=offsetIn(spot.paragraph,node,at), body=spot.paragraph.textContent;
        const left=body.slice(Math.max(0,offset-maxToken-1),offset).match(/[\p{L}\p{M}\p{N}_-]+$/u)?.[0] || "";
        const right=body.slice(offset,offset+maxToken+1).match(/^[\p{L}\p{M}\p{N}_-]+/u)?.[0] || "";
        joined=left+right;
        if (joined.length>maxToken || (!/^[\p{L}\p{M}]+$/u.test(joined) &&
            shortTrigger(joined,font.mode)===null)) return decline("Token crosses a formatting run");
        anchor=wordAnchor({root,font:font.first,original:joined},spot.paragraph,offset-left.length);
        const point=locateWord(anchor,joined);
        if (!point || !uniformWordStyle(point.nodes)) return decline("Token crosses a formatting run");
      }
    } else {
      if (!at) return decline("No letter before caret");
      const prev = [...node.substringData(Math.max(0,at-2),Math.min(at,2))].at(-1);
      if (!prev) return decline("No letter before caret");
      begin -= prev.length;
    }
    const original = joined ?? node.substringData(begin,end-begin);
    const output = kind === "word" ? shortTrigger(original,font.mode) : enc.nextLetter(original,font.mode);
    // The shared dictionary accepts ASCII input. Styled, previously converted
    // words use the owned cycle above. Short triggers always take precedence.
    const decoded = enc.decode(original,font.mode);
    const plain = decoded.normalize("NFD").replace(/\p{M}/gu,"");
    const source = globalSettings.italics && /^[a-z]+$/i.test(plain) ? plain : original;
    const token = kind === "word" && output === null &&
      (font.mode !== "plain" || globalSettings.italics || /^[0-9]/.test(source)) &&
      /^(?:[a-z]+(?:[-‑–][a-z]+)*|(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:st|nd|rd|th)?)$/i.test(source) ? source : null;
    if ((!output && !token) || output === original) return decline(kind === "word" ? "No matching word" : "No matching letter cycle");
    // Replacing a complete styled run can leave Chromium's <font face> in
    // place of the original spans. Locate its undo range in the paragraph.
    if (!anchor && kind==="word" && output && effectiveMode()!=="auto" && begin===0 && end===node.length)
      anchor=wordAnchor({root,node,begin,font:font.first,original},spot.paragraph);
    // Store two small same-run context slices only for the pending gesture;
    // they never leave the frame. If Word repaints, require the precise
    // structural address, unchanged paragraph neighbors and both slices.
    return {root,node,at,begin,end,original,output,token,anchor,font:font.first,encoding:font.mode,kind,
      ...landmark(root,node,spot.paragraph,begin,end)};
  }
  function landmark(root,node,paragraph,begin,end) {
    const host=paragraph.parentNode, path=[];
    for (let n=node;n && n!==root;n=n.parentNode) {
      if (path.length>=24) {path.length=0;break;}
      let index=0;for(let sib=n.previousSibling;sib;sib=sib.previousSibling) if (++index>1024) break;
      if (index>1024) {path.length=0;break;}
      path.push([index,n.nodeName]);
    }
    return {node,paragraph,host,prev:paragraph.previousSibling,next:paragraph.nextSibling,path:JSON.stringify(path),
      left:node.substringData(Math.max(0,begin-24),Math.min(24,begin)),right:node.substringData(end,24)};
  }
  function sameLocation(a,b) {
    if (a.left!==b.left || a.right!==b.right) return false;
    return a.node===b.node || (!a.node.isConnected && a.path!=="[]" && a.path===b.path &&
      a.host===b.host && a.prev===b.prev && a.next===b.next &&
      (a.paragraph===b.paragraph || !a.paragraph.isConnected));
  }
  function same(a,b) {
    return a && b && a.root===b.root && a.at===b.at && a.begin===b.begin &&
        a.end===b.end && a.original===b.original && a.output===b.output && a.token===b.token &&
        a.anchor?.offset===b.anchor?.offset && a.cycle===b.cycle && a.font===b.font && a.encoding===b.encoding && sameLocation(a,b);
  }
  function atOutput(root,text) {
    const pos = rawCaret(root);
    if (!pos || !textSpot(root,pos.node) || pos.at < text.length ||
        pos.node.substringData(pos.at-text.length,text.length) !== text) return null;
    return pos;
  }
  // Replacing the only text node wholesale can detach Word's font run.
  // Leave the untouched suffix in that run until Word has received the insert.
  function replaceWholeRun(anchor,range,original,output) {
    const first=original.codePointAt(0)>0xffff ? 2 : 1;
    if (first===original.length) return document.execCommand("insertText",false,output);
    range.setEnd(range.startContainer,first);
    if (!document.execCommand("insertText",false,output)) return false;
    const suffixAnchor={...anchor,offset:anchor.offset+output.length,left:(anchor.left+output).slice(-24)};
    const suffix=locateWord(suffixAnchor,original.slice(first));
    if (suffix && caretOffset(suffix.paragraph)===suffixAnchor.offset) {
      const sel=document.getSelection();
      sel.removeAllRanges();sel.addRange(suffix.range);
      if (selectedWord({anchor:suffixAnchor,output:original.slice(first)}))
        document.execCommand("delete",false);
    }
    // The insertion consumed the gesture. The caller checks the full result.
    return true;
  }
  function scriptureClipboard(runs,range) {
    const fragment=document.createElement("div");
    const style=getComputedStyle(range.startContainer.parentElement);
    for (const [text,italic] of runs) {
      const span=document.createElement("span");
      for (const key of ["fontFamily","fontSize","fontWeight","color","textDecorationLine","verticalAlign"])
        span.style[key]=style[key];
      span.style.fontStyle=italic ? "italic" : "normal";
      span.style.whiteSpace="pre-wrap";
      if (italic) {
        const i=document.createElement("i");i.textContent=text;span.append(i);
      } else span.textContent=text;
      fragment.append(span);
    }
    const data=new DataTransfer();
    data.setData("text/plain",runs.map(([text])=>text).join(""));
    data.setData("text/html",fragment.innerHTML);
    return data;
  }
  function jobRoot(job,node) {
    return editingRoot(node) || ((job.scriptureSelection || job.historyUndo) && KeyJayaPassage.clipboardOwner(node));
  }
  async function selectScripture(job,t,kind,clipboard) {
    const {anchor,output}=job, end=anchor.offset+output.length;
    const position=()=>{
      const point=locateWord(anchor,output);
      return point ? caretOffset(point.paragraph) : -1;
    };
    try {
      // A reference may have been invoked with the caret inside its suffix.
      // Word must see these movements too, or its paste can target the old caret.
      let at=position();
      if (at<anchor.offset || at>end) return;
      while (at<end) {
        if (!await sendWordCommand(job,"collapse-end",()=>position()===at) ||
            !await waitWord(job,()=>position()===at+1)) return;
        at++;
      }
      if (!await selectSuffix(job) || formatJob!==job || !selectedWord(job)) return;
      const receiver=document.activeElement;
      if (jobRoot(job,receiver)!==job.root) return;
      // The selection can live on Word's page while its model receives paste
      // in the clipboard element. Keep the selection and focus exactly there.
      const paste=new ClipboardEvent("paste",{bubbles:true,cancelable:true,clipboardData:clipboard});
      let accepted=!receiver.dispatchEvent(paste);
      if (!accepted && formatJob===job && receiver===job.root && selectedDomWord(job))
        accepted=document.execCommand("insertHTML",false,clipboard.getData("text/html"));
      if (!accepted) {job.failure="Word did not accept the edit";return;}
      formatJob=null;
      const point=locateWord(anchor,t.output);
      if (point && caretOffset(point.paragraph)===anchor.offset)
        document.getSelection().collapse(point.node,point.end);
      const finished=point && caretOffset(point.paragraph)===anchor.offset+t.output.length;
      undo=kind==="undo" ? null : {root:t.root,font:t.font,original:t.original,output:t.output,kind,anchor};
      if (t.scriptureRuns && t.typingItalic!==t.scriptureRuns.at(-1)[1]) {
        nextTypingStyle={root:t.root,anchor,output:t.output,italic:t.typingItalic};
        if (!t.typingItalic && job.placement)
          guardUpright({root:t.root,anchor,output:t.output,wordModel:true,done:true},job.placement);
      }
      lastHandled=true;
      last=finished ? (kind==="undo" ? "Restored original text" : "Converted") : "Sent passage to Word";
    } finally {
      if (formatJob===job) stopWordCommand();
    }
  }
  function apply(t, kind, retain, cycle) {
    const sel = document.getSelection();
    const span=t.anchor && locateWord(t.anchor,t.original);
    const before=rawCaret(t.root);
    const beforeSpot = before && textSpot(t.root,t.node);
    if (!beforeSpot || !sel.isCollapsed || !t.node.isConnected ||
        (t.anchor ? !span : t.node.substringData(t.begin,t.end-t.begin) !== t.original)) {last="Target changed before insertion"; return false;}
    // Proofing can split a short expansion into several runs before Backspace.
    // Remember its paragraph position before editing, while the trigger still exists.
    const anchor = t.shortExpansion ? {...(t.anchor || wordAnchor(t,beforeSpot.paragraph)),expansion:true} : t.anchor;
    if (kind==="undo" && anchor?.expansion && span.nodes.length>1 && officeRun(span.spot) &&
        caretOffset(beforeSpot.paragraph)===anchor.offset+t.original.length) {
      // Word can discard a cross-run DOM replacement on its next repaint.
      // Delete the suffix through Word, then replace the verified first run.
      // Keep one character of a multi-part passage in its original font run.
      // Word can then select the rest by paragraph even after spellchecking
      // has divided it into dozens of nodes.
      const tailStart=anchor.passage ? 1 : span.nodes[0].length-span.range.startOffset;
      startExpansionUndo(anchor,t.original,t.output,tailStart);
      return true;
    }
    const rich=t.scriptureRuns || (kind==="undo" && typeof anchor?.referenceItalic==="boolean");
    if (rich) {
      if (t.scriptureRuns) anchor.referenceItalic=italicAt(span.range.startContainer);
      const clipboard=scriptureClipboard(t.scriptureRuns || [[t.output,anchor.referenceItalic]],span.range);
      const job={root:t.root,anchor,output:t.original,scriptureSelection:true,
        bounds:KeyJayaPassage.scriptureBounds(t.root,span.paragraph,span.range),
        placement:officeRun(beforeSpot) && paragraphPosition(t.root,span.paragraph),
        passage:kind==="undo" && t.original.length>maxToken,failure:"Word did not select the scripture text"};
      formatJob=job;
      void selectScripture(job,t,kind,clipboard);
      return true;
    }
    const originalPlace=!anchor && landmark(t.root,t.node,beforeSpot.paragraph,t.begin,t.end);
    const r = span?.range || document.createRange();
    if (!span) {r.setStart(t.node,t.begin);r.setEnd(t.node,t.end);}
    sel.removeAllRanges(); sel.addRange(r);
    if (sel.rangeCount !== 1 || sel.anchorNode !== r.startContainer || sel.focusNode !== r.endContainer ||
        sel.anchorOffset !== r.startOffset || sel.focusOffset !== r.endOffset) {last="Word changed the replacement selection"; return false;}
    // insertText uses the browser's text editor, dispatches an editing event
    // to Word and participates in native Undo. Do not patch rendered nodes.
    let did = false;
    try {
      if (anchor?.expansion && officeRun(beforeSpot) && t.original.length>1 && r.startContainer===r.endContainer &&
          r.startOffset===0 && r.endOffset===r.startContainer.length) {
        did=replaceWholeRun(anchor,r,t.original,t.output);
      } else did=document.execCommand("insertText",false,t.output);
    } catch (_) {}
    if (!did) {
      if (span && selectedWord({anchor:t.anchor,output:t.original}) && before.node.isConnected) sel.collapse(before.node,before.at);
      else if (!sel.isCollapsed && sel.anchorNode === t.node && sel.focusNode === t.node &&
          sel.anchorOffset === t.begin && sel.focusOffset === t.end &&
          t.node.isConnected && t.node.substringData(t.begin,t.end-t.begin) === t.original) sel.collapse(before.node,before.at);
      last = "Word did not accept the edit"; undo = null; return false;
    }
    // Only move a collapsed caret at the start of the exact replacement.
    // Word may have repainted its run, so prove the old position and both
    // neighboring pieces of text if the text node identity has changed.
    const end = t.begin+t.output.length;
    function verify(pos) {
      const spot=pos && textSpot(t.root,pos.node);
      return !!(spot && editingRoot(pos.node)===t.root && chosenFont(spot,pos.node)?.first===t.font &&
        pos.node.length>=end && pos.node.substringData(t.begin,t.output.length)===t.output &&
        sameLocation(originalPlace,landmark(t.root,pos.node,spot.paragraph,t.begin,end)));
    }
    function finishEdit(repair) {
      if (anchor) {
        const point=locateWord(anchor,t.output);
        if (!point) return null;
        if (repair && caretOffset(point.paragraph)===anchor.offset) sel.collapse(point.node,point.end);
        return caretOffset(point.paragraph)===anchor.offset+t.output.length ? {node:point.node,at:point.end} : null;
      }
      const pos=rawCaret(t.root);
      if (!pos || !verify(pos)) return null;
      if (pos.at===end) return pos;
      if (repair && pos.at===t.begin) {
        sel.collapse(pos.node,end);
        return sel.isCollapsed && sel.focusNode===pos.node && sel.focusOffset===end ? {node:pos.node,at:end} : null;
      }
      return null;
    }
    const finish = finishEdit(true);
    const record = finish && kind !== "undo" ? {root:t.root,font:t.font,original:retain ?? t.original,
      output:t.output,kind,cycle,...(anchor ? {anchor} : {node:finish.node,at:finish.at,
        place:landmark(t.root,finish.node,textSpot(t.root,finish.node).paragraph,t.begin,end)})} : null;
    undo = record;
    last = finish ? (kind === "undo" ? "Restored original text" : "Converted") : "Word did not confirm the final caret";
    // Word can also move the selection in its next animation frame. Watch
    // this one unchanged node for two frames only. Any new input, mutation,
    // click, modifier, navigation, composition or nonmatching selection wins.
    if (!span && finish?.node === t.node && finish.at === end) {
      let id = 0, count = 0, active = true;
      const watch = new MutationObserver(() => invalidateRepair());
      function selectionChanged() {
        const pos=rawCaret(t.root);
        if (!pos || pos.node!==t.node || (pos.at!==t.begin && pos.at!==end)) stop();
      }
      const stop = () => {active=false; cancelAnimationFrame(id); watch.disconnect(); document.removeEventListener("selectionchange",selectionChanged); if (stopRepair === stop) stopRepair=null;};
      document.addEventListener("selectionchange",selectionChanged);
      stopRepair = stop;
      watch.observe(t.root,{childList:true,subtree:true,characterData:true});
      function check() {
        if (!active) return;
        const pos = rawCaret(t.root);
        if (watch.takeRecords().length || !pos || pos.node !== t.node || editingRoot(t.node) !== t.root ||
            (pos.at !== end && pos.at !== t.begin)) { stop(); return; }
        if (pos.at === t.begin && finishEdit(true)) undo = record;
        if (++count < 2) id=requestAnimationFrame(check); else stop();
      }
      id=requestAnimationFrame(check);
    }
    return true;
  }

  function ownedCaret(log,root) {
    if (log?.anchor && log.root===root) {
      const point=locateWord(log.anchor,log.output);
      if (point && caretOffset(point.paragraph)===log.anchor.offset+log.output.length)
        return {node:point.node,at:point.end};
      return null;
    }
    const pos = log && log.root === root && atOutput(root,log.output);
    const spot = pos && textSpot(root,pos.node);
    return spot && pos.at===log.at && chosenFont(spot,pos.node)?.first===log.font &&
      sameLocation(log.place,landmark(root,pos.node,spot.paragraph,pos.at-log.output.length,pos.at)) ? pos : null;
  }
  const mayUndo=(log,root)=>!!ownedCaret(log,root);
  // At a page break Word edits only the visible fragment. The page layout
  // contains the other fragments with the same paragraph IDs. Read them to
  // establish the full range before asking Word to reveal it in the editor.
  function pagedPassage(log,root) {
    const a=log?.anchor;
    if (log?.root!==root || !a?.passage || !a.paraId || !a.paraEid) return null;
    const caret=rawCaret(root), spot=caret && textSpot(root,caret.node), p=spot?.paragraph;
    if (!officeRun(spot) || p.getAttribute("paraid")!==a.paraId || p.getAttribute("paraeid")!==a.paraEid ||
        chosenFont(spot,caret.node)?.first!==a.font) return null;
    const at=caretOffset(p);
    if (at<=0 || at>=log.output.length) return null;
    const selector='.ParaWrappingDiv > .Paragraph[paraid="'+CSS.escape(a.paraId)+'"][paraeid="'+CSS.escape(a.paraEid)+'"]';
    const pages=Array.from(p.ownerDocument.querySelectorAll(selector));
    const active=pages.findIndex(page=>page.parentElement.classList.contains("HiddenParagraph"));
    if (active<=0 || pages.slice(active+1).some(page=>page.parentElement.classList.contains("HiddenParagraph"))) return null;
    const normalize=s=>s.replaceAll("\u00a0"," ");
    const textOf=page=>Array.from(page.querySelectorAll(".TextRun:not(.EOP)"),n=>n.textContent).join("");
    if (normalize(textOf(pages[active]))!==normalize(textOf(p))) return null;
    const head=pages.slice(0,active).map(textOf).join("");
    const body=normalize(head+p.textContent), end=head.length+at, offset=end-log.output.length;
    if (offset<0 || body.slice(offset,end)!==normalize(log.output) ||
        body.slice(Math.max(0,offset-24),offset)!==normalize(a.left) ||
        body.slice(end,end+24)!==normalize(a.right)) return null;
    return {...a,paragraph:p,host:p.parentNode,prev:p.previousSibling,next:p.nextSibling,offset};
  }
  function italicAt(node) {
    return /^(italic|oblique)/.test(getComputedStyle(node.parentElement).fontStyle);
  }
  function uniformWordStyle(nodes) {
    const style=getComputedStyle(nodes[0].parentElement);
    const properties=["fontFamily","fontSize","fontStyle","fontWeight","color","verticalAlign","textDecorationLine"];
    return nodes.every(node=>{
      const current=getComputedStyle(node.parentElement);
      return properties.every(key=>current[key]===style[key]);
    });
  }

  function offsetIn(paragraph,node,at) {
    if (!node || !paragraph.contains(node)) return -1;
    const r=document.createRange();
    r.selectNodeContents(paragraph);r.setEnd(node,at);
    return r.toString().length;
  }
  function caretOffset(paragraph) {
    const s=document.getSelection();
    if (s?.rangeCount!==1 || !s.isCollapsed || !paragraph.contains(s.focusNode)) return -1;
    const root=paragraph.closest(selector), pos=root && rawCaret(root);
    return pos ? offsetIn(paragraph,pos.node,pos.at) : offsetIn(paragraph,s.focusNode,s.focusOffset);
  }
  function wordAnchor(t,paragraph,offset=offsetIn(paragraph,t.node,t.begin)) {
    const text=paragraph.textContent;
    return {root:t.root,font:t.font,paragraph,host:paragraph.parentNode,prev:paragraph.previousSibling,
      next:paragraph.nextSibling,offset,left:text.slice(Math.max(0,offset-24),offset),
      right:text.slice(offset+t.original.length,offset+t.original.length+24)};
  }
  function anchoredParagraph(a) {
    const p=a.paragraph.isConnected ? a.paragraph : a.prev ? a.prev.nextSibling : a.host.firstChild;
    if (!p || p.nodeType!==Node.ELEMENT_NODE || !a.root.contains(p) ||
        p.parentNode!==a.host || (p!==a.paragraph && (p.previousSibling!==a.prev || p.nextSibling!==a.next))) return null;
    if (a.paraId && (p.getAttribute("paraid")!==a.paraId || p.getAttribute("paraeid")!==a.paraEid)) return null;
    return p;
  }
  function locateWord(a,output) {
    // Word routinely replaces spelling and font spans after a command. Resolve
    // only the same paragraph offset, word, neighboring text and encoding.
    const p=anchoredParagraph(a);
    if (!p) return null;
    const body=p.textContent, end=a.offset+output.length;
    const sameSpaces=(x,y)=>x.replaceAll("\u00a0"," ")===y.replaceAll("\u00a0"," ");
    const sameContext=(x,y)=>x===y || ((a.typing || a.expansion) && sameSpaces(x,y));
    const value=body.slice(a.offset,end);
    if (!sameContext(body.slice(Math.max(0,a.offset-24),a.offset),a.left) ||
        (value!==output && !(a.expansion && sameSpaces(value,output))) ||
        !sameContext(body.slice(end,end+24),a.right)) return null;
    const walk=document.createTreeWalker(p,NodeFilter.SHOW_TEXT), range=document.createRange(), nodes=[];
    let start=0;
    while (walk.nextNode()) {
      const node=walk.currentNode;
      if (node.length && start<end && start+node.length>a.offset) {
        const spot=textSpot(a.root,node);
        if (!spot || spot.paragraph!==p || chosenFont(spot,node)?.first!==a.font) return null;
        if (!nodes.length) range.setStart(node,a.offset-start);
        nodes.push(node);
        if (end<=start+node.length) {
          range.setEnd(node,end-start);
          if (nodes.length>1 && range.cloneContents().querySelector(
              'br,.EOP,.Padding,[hidden],[inert],[contenteditable=false],a[href],del,button,input,canvas')) return null;
          return {node,end:end-start,paragraph:p,spot,range,nodes};
        }
      }
      start+=node.length;
    }
    return null;
  }
  const officeRun=spot=>spot?.run.matches('.TextRun[data-contrast],.TextRun[class*="SCXW"][class*="BCX"]');
  function modelItalic(point) {
    if (!point || !officeRun(point.spot)) return false;
    return /^(italic|oblique)/.test(getComputedStyle(point.spot.normal).fontStyle);
  }
  function formattingWord(job) {
    if (job.continuation) return continuationPoint(job,job.output);
    const exact=locateWord(job.anchor,job.output);
    if (exact || !job.allowCapital || !/^[a-z]/.test(job.output)) return exact;
    // Word may capitalize the initial while repainting a sentence-start
    // conversion. Require the same anchored range and all other characters.
    const capital=job.output[0].toUpperCase()+job.output.slice(1);
    const point=locateWord(job.anchor,capital);
    if (point) {job.output=capital;job.capitalized=true;}
    return point;
  }
  function selectedWord(job) {
    if (job.scriptureSelection) {
      const size=KeyJayaPassage.scriptureHighlight(job.bounds,job.output);
      if (size!==null) return size===job.output.length;
    }
    return selectedDomWord(job);
  }
  function selectedDomWord(job) {
    const point=formattingWord(job), sel=document.getSelection();
    if (!point || sel.rangeCount!==1 || sel.isCollapsed) return false;
    const r=sel.getRangeAt(0);
    return offsetIn(point.paragraph,r.startContainer,r.startOffset)===job.anchor.offset &&
      offsetIn(point.paragraph,r.endContainer,r.endOffset)===job.anchor.offset+job.output.length;
  }
  function collapseWord(job) {
    if (!selectedWord(job)) return;
    const p=formattingWord(job);
    if (p) document.getSelection().collapse(p.node,p.end);
  }
  function stopWordCommand() {
    if (!formatJob) return;
    if (formatJob.historyUndo) {formatJob=null;return;}
    if (formatJob.scriptureSelection) {
      const sel=document.getSelection();
      if (formatJob.root.contains(sel.focusNode) && !sel.isCollapsed && selectedSuffixLength(formatJob)>0)
        sel.collapseToEnd();
      lastHandled=false;last=formatJob.failure;
    } else if (formatJob.continuation || formatJob.expansionUndo) {
      const job=formatJob;
      if (job.expansionUndo && job.finishIfDeleted?.()) return;
      const sel=document.getSelection(), p=job.revealPage && anchoredParagraph(job.anchor);
      // If a collaborative edit invalidates the range during the first jump,
      // release our selection at its original end without deleting anything.
      const selectedPage=p && sel.rangeCount===1 && !sel.isCollapsed && sel.getRangeAt(0);
      if (selectedSuffixLength(job)>0 || (selectedPage && p.contains(selectedPage.startContainer) &&
          offsetIn(p,selectedPage.endContainer,selectedPage.endOffset)===job.anchor.offset+job.output.length))
        sel.collapseToEnd();
      if (job.following && editingRoot(job.root)===job.root && (selectedSuffixLength(job)===0 || job.revealPage?.()))
        document.execCommand("insertText",false,job.following);
    } else {
      collapseWord(formatJob);last=formatJob.failure || last;
    }
    formatJob=null;
  }
  // Only inspect a formatting control outside editable content. A ribbon can
  // live in the editor frame or in a containing Word frame.
  function italicButton(doc=document) {
    const controls=doc.querySelectorAll('button[aria-pressed],[role="button"][aria-pressed],[role="checkbox"][aria-checked]');
    let result=null;
    for (const control of controls) {
      if (control.closest('[contenteditable]:not([contenteditable=false]),[role=dialog],[role=menu],[hidden],[inert],[aria-hidden=true]') ||
          control.matches(':disabled,[aria-disabled=true]') || !control.getClientRects().length) continue;
      const labels=[control.getAttribute("aria-label"),control.title];
      const commands=[control.id,control.getAttribute("data-unique-id"),control.getAttribute("data-automation-id")];
      if (!labels.some(label=>/^italics?(?:$|[\s,(–:-])/i.test(label || "")) &&
          !commands.some(id=>/(?:^|[-_.])italic(?:$|[-_.])/i.test(id || "")) &&
          !/^(?:ctrl|control)\+i$/i.test(control.getAttribute("aria-keyshortcuts") || "")) continue;
      const state=control.getAttribute("aria-pressed") ?? control.getAttribute("aria-checked");
      if (state!=="true" && state!=="false") continue;
      if (result && result.on!==(state==="true")) return null;
      result={control,on:state==="true"};
    }
    return result;
  }
  function nearbyItalicButton() {
    let frame=window;
    try {
      while (frame) {
        const button=italicButton(frame.document);
        if (button || frame===frame.parent) return button;
        frame=frame.parent;
      }
    } catch { /* A cross-origin Word ribbon answers through the extension. */ }
    return null;
  }
  // Word updates the ribbon independently of its text runs, including after
  // proofing has finished. Observe only the button a formatting check found.
  let watchedButton=null, buttonObserver=null;
  function watchItalicButton(button) {
    if (watchedButton===button) return;
    buttonObserver?.disconnect();
    watchedButton=button;
    if (!button) return;
    const state=()=>button.getAttribute("aria-pressed") ?? button.getAttribute("aria-checked");
    let previous=state();
    buttonObserver=new MutationObserver(()=>{
      const next=state(), enabled=previous==="false" && next==="true";
      previous=next;
      if (!enabled) return;
      // One notification per observation. The editor rechecks both its
      // caret and the live button before it sends a formatting command.
      watchItalicButton(null);
      if (uprightGuard) ribbonEnabled();
      else chrome.runtime.sendMessage({type:"keyjaya-word-ribbon-enabled"}).catch(()=>{});
    });
    buttonObserver.observe(button,{attributes:true,attributeFilter:["aria-pressed","aria-checked"]});
  }
  async function wordItalicState() {
    const local=nearbyItalicButton();
    if (local) {
      if (uprightGuard) watchItalicButton(local.control);
      return local.on;
    }
    try {
      const reply=await chrome.runtime.sendMessage({type:"keyjaya-read-word-italic"});
      if (typeof reply?.pressed==="boolean") return reply.pressed;
    } catch { /* Word may hide its ribbon. */ }
  }
  const visibleText=text=>text.replace(/[\u200b\ufeff]/gu,"");
  function paragraphPosition(root,paragraph) {
    const path=[];
    for (let el=paragraph;el!==root;el=el.parentElement) {
      if (!el?.parentElement) return null;
      path.push(Array.prototype.indexOf.call(el.parentElement.children,el));
    }
    return path.join("/");
  }
  function atTypingBoundary(guard) {
    const {root,anchor,output}=guard.job, sel=document.getSelection();
    if (editingRoot(root)!==root || !sel?.isCollapsed || !root.contains(sel.focusNode)) return false;
    const paragraph=parent(sel.focusNode)?.closest(".Paragraph,p");
    if (!paragraph || (paragraph!==anchor.paragraph && (anchor.paragraph.isConnected ||
        guard.path===null || paragraphPosition(root,paragraph)!==guard.path))) return false;
    const caret=rawCaret(root);
    const at=caret && paragraph.contains(caret.node) ? offsetIn(paragraph,caret.node,caret.at)
      : offsetIn(paragraph,sel.focusNode,sel.focusOffset);
    const text=paragraph.textContent;
    const left=visibleText(text.slice(0,at)), right=visibleText(text.slice(at));
    if (left.length!==guard.offset+output.length || !right.startsWith(visibleText(anchor.right))) return false;
    const word=left.slice(guard.offset);
    return (word===output || word===output.replace(/^[a-z]/,ch=>ch.toUpperCase())) &&
      left.slice(0,guard.offset).endsWith(visibleText(anchor.left));
  }
  function clearUprightGuard() {
    if (uprightGuard) {
      clearTimeout(uprightGuard.timer);
      uprightGuard=null;
      watchItalicButton(null);
    }
  }
  function ribbonEnabled() {
    const guard=uprightGuard;
    if (guard && !formatJob && atTypingBoundary(guard)) {
      guard.retried=false;
      clearTimeout(guard.timer);
      void checkUpright(guard);
    }
  }
  async function checkUpright(guard) {
    if (uprightGuard!==guard || guard.reading) return;
    if (!formatJob && !pending && !otherCtrlHeld && atTypingBoundary(guard)) {
      guard.reading=true;
      const pressed=await wordItalicState();
      guard.reading=false;
      if (uprightGuard!==guard || formatJob || !atTypingBoundary(guard)) return;
      const caret=rawCaret(guard.job.root);
      const interrupted=pressed===undefined && !guard.job.done && !guard.job.resetDelivered &&
        caret && italicAt(caret.node);
      if (pressed===false) {guard.retried=false;typingReport="ribbon-off";}
      else if (pressed===undefined && typingReport==="checking") typingReport="ribbon-unavailable";
      if ((pressed===true || interrupted) && !guard.retried) {
        guard.retried=true;
        const job=guard.job;
        formatJob=job;
        typingReport=pressed===true ? "ribbon-on" : "caret-italic";
        try {
          if (await sendWordCommand(job,"italic",()=>uprightGuard===guard && atTypingBoundary(guard)))
            typingReport="shortcut-delivered";
          else typingReport="shortcut-unconfirmed";
        } finally {if (formatJob===job) formatJob=null;}
      }
    }
    // A Word rerender may replace the button itself. Rediscover it while
    // the same caret is idle, even if the first proofing pass took seconds.
    if (uprightGuard===guard && (performance.now()<guard.until || atTypingBoundary(guard))) {
      guard.interval=Math.min(guard.interval*2,1200);
      clearTimeout(guard.timer);
      guard.timer=setTimeout(()=>void checkUpright(guard),guard.interval);
    } else if (uprightGuard===guard && typingReport==="checking") typingReport="boundary-unconfirmed";
  }
  function guardUpright(job,path) {
    clearUprightGuard();
    const guard={job,offset:visibleText(job.anchor.paragraph.textContent.slice(0,job.anchor.offset)).length,
      path,interval:45,retried:false,until:performance.now()+1800};
    uprightGuard=guard;
    typingReport="checking";
    guard.timer=setTimeout(()=>void checkUpright(guard),65);
  }
  function clearContinuation() {
    clearTimeout(continuation?.timer);
    continuation?.observer.disconnect();
    continuation=null;
  }
  function scheduleContinuation(run,delay) {
    clearTimeout(run.timer);
    run.timer=setTimeout(()=>{
      run.timer=null;
      void checkContinuation(run);
    },delay);
  }
  function startContinuation(root,anchor,typed="") {
    clearContinuation();
    anchor.typing=true;
    const run={root,anchor,typed,deadline:performance.now()+750};
    // Proofing can replace the paragraph, split its text runs, or restyle
    // them after Word has already shown the whole phrase upright.
    run.observer=new MutationObserver(()=>{
      if (continuation!==run) return;
      const paragraph=anchoredParagraph(run.anchor);
      if (!paragraph) {clearContinuation();return;}
      if (run.paragraph!==paragraph) observe(paragraph);
      if (run.timer || !run.typed || formatJob?.continuation) return;
      run.deadline=performance.now()+750;
      scheduleContinuation(run,80);
    });
    function observe(paragraph) {
      run.paragraph=paragraph;
      run.observer.disconnect();
      run.observer.observe(paragraph,{subtree:true,childList:true,characterData:true,attributes:true,
        attributeFilter:["class","style"]});
      run.observer.observe(run.anchor.host,{childList:true});
    }
    observe(anchor.paragraph);
    continuation=run;
    return run;
  }
  // A hidden ribbon gives no reliable signal at a collapsed caret. Inspect
  // only text the writer actually types at the end of our converted word.
  function continuationPoint(run,typed=run.typed) {
    const p=anchoredParagraph(run.anchor);
    if (!p) return null;
    const text=p.textContent.slice(run.anchor.offset,run.anchor.offset+typed.length);
    // Chromium changes a trailing space from NBSP to space on the next key.
    if (text.replaceAll("\u00a0"," ")!==typed.replaceAll("\u00a0"," ")) return null;
    return locateWord(run.anchor,text);
  }
  function selectedSuffixLength(job) {
    if (job.scriptureSelection) {
      const size=KeyJayaPassage.scriptureHighlight(job.bounds,job.output);
      if (size!==null) return size;
    }
    const p=formattingWord(job), sel=document.getSelection();
    if (!p || sel.rangeCount!==1) return -1;
    const end=job.anchor.offset+job.output.length;
    if (sel.isCollapsed) return caretOffset(p.paragraph)===end ? 0 : -1;
    const range=sel.getRangeAt(0);
    const start=offsetIn(p.paragraph,range.startContainer,range.startOffset);
    return start>=(job.passage ? 0 : job.anchor.offset) && offsetIn(p.paragraph,range.endContainer,range.endOffset)===end
      ? end-start : -1;
  }
  async function selectSuffix(job) {
    // Word keeps its own selection and can publish the browser range after
    // keyup. Start at its typing caret and wait for each native movement.
    let size=selectedSuffixLength(job);
    if (job.passage && (size>0 || job.anchor.offset<job.output.length && size===0)) {
      // Ctrl+Shift+Up stops at a paragraph or a soft break. Word may include
      // the prefix on the last jump. Trim that prefix before permitting the
      // native deletion, with the selection end fixed at our original caret.
      while (size!==job.output.length) {
        const grow=size<job.output.length;
        const command=grow ? "select-paragraph-start" : "trim-right";
        if (!await sendWordCommand(job,command,()=>selectedSuffixLength(job)===size)) return false;
        if (!await waitWord(job,()=>{
          const next=selectedSuffixLength(job);
          return grow ? next>size : next>=job.output.length && next<size;
        })) return false;
        size=selectedSuffixLength(job);
      }
      return selectedWord(job);
    }
    while (size>=0 && size<job.output.length) {
      // A word movement is useful within a phrase. Use character movement
      // at its left edge so the preceding italic word stays outside it.
      const remaining=job.output.slice(0,job.output.length-size);
      const wholePrefix=job.expansionUndo && (!job.anchor.left || /\s$/u.test(job.anchor.left)) &&
        /^[\p{L}\p{N}\p{M}]{2,}\s*$/u.test(remaining);
      const command=wholePrefix || /[ \u00a0][A-Za-z0-9]{2,}[ \u00a0]*$/.test(remaining) ? "select-word" : "extend-left";
      if (!await sendWordCommand(job,command,()=>selectedSuffixLength(job)===size)) {
        job.report="continuation-selection-key-unconfirmed";return false;
      }
      if (!await waitWord(job,()=>selectedSuffixLength(job)>size)) return false;
      size=selectedSuffixLength(job);
    }
    return selectedWord(job);
  }
  function startExpansionUndo(anchor,original,trigger,tailStart,revealPage=null) {
    const prefix=original.slice(0,tailStart);
    const tailAnchor={...anchor,offset:anchor.offset+tailStart,left:(anchor.left+prefix).slice(-24)};
    const job={root:anchor.root,anchor:tailAnchor,output:original.slice(tailStart),
      expansionUndo:true,passage:anchor.passage,revealPage};
    undo=null;formatJob=job;
    void restoreExpansion(job,anchor,prefix,trigger);
  }
  async function restoreExpansion(job,anchor,prefix,trigger) {
    job.following="";
    // The trusted Backspace may finish before its keyup or the native reply.
    // Complete the replacement as soon as Word exposes the exact saved prefix.
    job.finishIfDeleted=()=>{
      if (!job.deleting || formatJob!==job || editingRoot(job.root)!==job.root) return false;
      const p=locateWord(anchor,prefix);
      if (!p || p.nodes.length!==1 || caretOffset(p.paragraph)!==anchor.offset+prefix.length) return false;
      const output=trigger+job.following;
      formatJob=null;
      return apply({root:job.root,node:p.node,begin:p.range.startOffset,end:p.end,anchor,
        original:prefix,output,font:anchor.font},"undo");
    };
    try {
      if (job.revealPage) {
        // This trusted selection exposes the entire logical paragraph. Only
        // the editable range, including both unchanged neighbors, authorizes deletion.
        if (!await sendWordCommand(job,"select-paragraph-start",job.revealPage) ||
            !await waitWord(job,()=>locateWord(anchor,prefix+job.output) && selectedSuffixLength(job)>0)) return;
        job.revealPage=null;
      }
      const selected=()=>formatJob===job && editingRoot(job.root)===job.root &&
        locateWord(anchor,prefix+job.output) && selectedWord(job);
      if (!await selectSuffix(job) || !selected()) return;
      job.deleting=true;
      if (await sendWordCommand(job,"remove-selection",selected)) await waitWord(job,job.finishIfDeleted);
    } finally {
      if (formatJob===job) stopWordCommand();
    }
  }
  async function checkContinuation(run) {
    if (continuation!==run || editingRoot(run.root)!==run.root) return;
    const p=continuationPoint(run);
    if (formatJob || !p || caretOffset(p.paragraph)!==run.anchor.offset+run.typed.length) {
      if (performance.now()<run.deadline) {scheduleContinuation(run,40);return;}
      clearContinuation();return;
    }
    if (p.nodes.some(italicAt)) {
      const job={root:run.root,anchor:run.anchor,output:p.range.toString(),continuation:true};
      formatJob=job;
      await formatInWord(job,false,job.output,false,null);
      if (continuation!==run) return;
      if (!job.done) {typingReport=job.report || "continuation-unconfirmed";return;}
      typingReport="continuation-restored";
    } else if (typingReport!=="continuation-restored") typingReport="continuation-upright";
    // Keep the recent words anchored across pauses so that proofing edits
    // can be checked against what the writer typed, even across split runs.
    if (run.typed.length>192 && continuationPoint(run)) {
      const recent=Array.from(run.typed).slice(-96).join("");
      const offset=run.anchor.offset+run.typed.length-recent.length;
      const anchor=wordAnchor({root:run.root,font:run.anchor.font,original:recent},anchoredParagraph(run.anchor),offset);
      startContinuation(run.root,anchor,recent);
    }
  }
  function followTyping(guard,root,e,key=e.key,formatterCtrl=false) {
    if (!guard && !continuation) return;
    if (e.key==="Shift") return;
    if ([...key].length!==1 || (e.ctrlKey && !formatterCtrl) || e.altKey || e.metaKey || letterMatch(e) || wordMatch(e)) {
      clearContinuation();return;
    }
    if (guard?.job.wordModel && atTypingBoundary(guard)) {
      const pos=rawCaret(root), paragraph=pos && textSpot(root,pos.node)?.paragraph;
      if (paragraph) {
        const anchor=wordAnchor({root,font:guard.job.anchor.font,original:""},paragraph,offsetIn(paragraph,pos.node,pos.at));
        startContinuation(root,anchor);
      }
    }
    const run=continuation;
    if (!run) return;
    // Word can repaint several keystrokes together. Verify the whole burst
    // against the paragraph and caret in checkContinuation after it commits.
    if (root!==run.root || !document.getSelection()?.isCollapsed) {
      clearContinuation();return;
    }
    run.key=key;
    run.typed+=key;
    run.deadline=performance.now()+750;
    scheduleContinuation(run,150);
  }
  async function waitWord(job,check) {
    const deadline=performance.now()+650;
    do {
      if (formatJob!==job || jobRoot(job,document.activeElement)!==job.root) return false;
      if (check()) return true;
      await new Promise(done=>setTimeout(done,12));
    } while(performance.now()<deadline);
    return false;
  }
  async function sendWordCommand(job,command,valid) {
    if (!valid() || formatJob!==job) return false;
    const ticket={job,command,valid,key:null,keyUp:false,modifiers:new Set(),expires:performance.now()+650};
    expectedFormatKey=ticket;
    try {
      const ack=await chrome.runtime.sendMessage({type:job.expansionUndo || job.passage ? "keyjaya-word-undo" : "keyjaya-word-format",command});
      ticket.posted=ack?.ok===true;
      // Wait for the entire chord. Sending Right while Ctrl or Shift from
      // the preceding command is still down moves or extends the selection.
      return ack?.ok && await waitWord(job,()=>ticket.keyUp && !ticket.modifiers.size);
    } catch {return false;}
    finally {
      if (expectedFormatKey===ticket) {
        ticket.closed=true;
        if ((!ticket.posted || ticket.keyUp) && !ticket.modifiers.size) expectedFormatKey=null;
        else setTimeout(()=>{if (expectedFormatKey===ticket) expectedFormatKey=null;},
                        Math.max(0,ticket.expires-performance.now()));
      }
    }
  }
  async function formatInWord(job,italic,original,originalItalic,cycle) {
    const {anchor,root}=job;
    const point=()=>formattingWord(job);
    const atEnd=()=>{const p=point();return !!p && caretOffset(p.paragraph)===anchor.offset+job.output.length;};
    const styleState=()=>{
      const p=point();
      if (!p) return "missing";
      const styles=new Set(p.nodes.map(node=>{
        if (job.continuation) return italicAt(node);
        const spot=textSpot(root,node);
        if (originalItalic && italicAt(node)) return true;
        return officeRun(spot) ? modelItalic({spot}) : italicAt(node);
      }));
      return styles.size>1 ? "mixed" : styles.has(italic) ? "confirmed" : "unchanged";
    };
    const confirmed=()=>styleState()==="confirmed";
    async function selectTarget() {
      if (job.continuation) return selectSuffix(job);
      return selectedWord(job) || (await sendWordCommand(job,"select-word",atEnd) &&
        await waitWord(job,()=>selectedWord(job)));
    }
    try {
      job.failure="Word did not confirm the converted word";
      job.report="continuation-caret-unconfirmed";
      if (!await waitWord(job,atEnd)) return;
      // Collapsing Word's own selection establishes the insertion style of
      // that run, including on a second spelling that is already italic.
      if (!confirmed() || italic!==originalItalic) {
        job.failure="Word did not select the converted word";
        job.report="continuation-selection-unconfirmed";
        if (!await selectTarget()) return;
        if (!confirmed()) {
          job.failure="Word did not confirm its italic command";
          job.report="continuation-format-key-unconfirmed";
          const mixed=styleState()==="mixed";
          if (!await sendWordCommand(job,"italic",()=>selectedWord(job))) return;
          if (job.continuation) {
            job.report="continuation-style-unconfirmed";
            // On a mixed selection Word can turn every character italic on
            // the first Ctrl+I. Toggle again only after observing that change.
            if (mixed && await waitWord(job,()=>styleState()!=="mixed") && styleState()==="unchanged" &&
                !await sendWordCommand(job,"italic",()=>selectedWord(job))) return;
            if (!await waitWord(job,confirmed)) return;
          } else if (!confirmed() && await waitWord(job,()=>confirmed() || styleState()==="mixed") && styleState()==="mixed") {
            // Sentence capitalization can recreate the upright initial even
            // as Word applies italics to the rest of the selection.
            if (!await selectTarget() || !await sendWordCommand(job,"italic",()=>selectedWord(job))) return;
          }
          if (!confirmed() && styleState()!=="mixed") return;
        }
        job.failure="Word did not confirm the final caret";
        job.report="continuation-collapse-unconfirmed";
        if (selectedWord(job) && !await sendWordCommand(job,"collapse-end",()=>selectedWord(job))) return;
        if (!await waitWord(job,atEnd)) return;
      }
      // Word owns the typing style here. Chromium can report upright while
      // Word still has italics on. Undo precisely the style change KeyJaya
      // made, at the collapsed caret, through Word's own italic command.
      const caret=displayCaret(root), caretSpot=caret && textSpot(root,caret.node);
      const inheritedItalic=italic!==originalItalic
        ? (await wordItalicState() ?? (officeRun(caretSpot) ? modelItalic({spot:caretSpot}) : italic))
        : originalItalic;
      if (formatJob!==job || !atEnd()) return;
      if (italic!==originalItalic && inheritedItalic!==originalItalic) {
        job.failure="Word did not restore the typing style";
        job.resetting=true;
        if (!await sendWordCommand(job,"italic",atEnd)) return;
      }
      if (!atEnd()) return;
      if (!confirmed()) {
        job.failure="Word retained mixed formatting";
        nextTypingStyle={root,anchor,output:job.output,italic:originalItalic};
        return;
      }
      if (!job.continuation) {
        rememberStyle(job,original,originalItalic,cycle);
        last=cycle ? (italic ? "Word confirmed italics" : "Converted") : "Restored original formatting";
      }
      job.done=true;
    } catch {
      // A closed frame or detached range ends this edit. The final check
      // below restores only a selection still owned by this command.
    } finally {
      if (formatJob===job) {
        if (!job.done) stopWordCommand();
        formatJob=null;
      }
      const guard=uprightGuard;
      if (guard?.job===job) {
        clearTimeout(guard.timer);
        guard.timer=setTimeout(()=>void checkUpright(guard),45);
      }
    }
  }
  function rememberStyle(job,original,originalItalic,cycle) {
    const {root,anchor,output}=job;
    if (cycle && job.capitalized) cycle={...cycle,forms:cycle.forms.map(form=>
      form.replace(/^[a-z]/,letter=>letter.toUpperCase()))};
    undo=cycle ? {root,anchor,font:anchor.font,original,originalItalic,output,kind:"word",cycle} : null;
    nextTypingStyle={root,anchor,output,italic:originalItalic};
  }

  // Keep Word's original font run. In particular, replacing the last text
  // in a ScaGoudy run with insertHTML can discard the entire font wrapper.
  function styledEdit(t, output, italic, original, originalItalic, cycle) {
    const before=rawCaret(t.root), spot=before && textSpot(t.root,t.node);
    if (!spot || before.node!==t.node || before.at!==t.at) return false;
    const sel=document.getSelection(), anchor=t.anchor || wordAnchor(t,spot.paragraph);
    const originalPoint=locateWord(anchor,t.original);
    if (!originalPoint) return false;
    const path=cycle && italic && !originalItalic ? paragraphPosition(t.root,originalPoint.paragraph) : null;
    const changed=t.original!==output;
    if (changed && !apply({...t,anchor,output},"word",original)) return false;
    invalidateRepair();
    const job={root:t.root,anchor,output,allowCapital:!!cycle,italic,original,originalItalic,cycle};
    if (cycle && italic && !originalItalic) guardUpright(job,path);
    const point=()=>formattingWord(job);
    const atEnd=()=>{
      const p=point();
      return p && caretOffset(p.paragraph)===anchor.offset+output.length;
    };
    const p=point();
    if (!p) {last="Word did not confirm the converted word";return changed;}
    if (!changed) sel.collapse(p.node,p.end);
    if (officeRun(spot) || officeRun(p.spot) || p.paragraph.querySelector('.TextRun[data-contrast],.TextRun[class*="SCXW"][class*="BCX"]') ||
        t.root.matches(".WACEditing.EditingSurfaceBody")) {
      job.wordModel=true;
      formatJob=job;
      last="Word did not confirm the styled edit";
      job.finished=formatInWord(job,italic,original,originalItalic,cycle);
      return true;
    }
    if (!atEnd()) {last="Word did not confirm the final caret";return changed;}
    const confirmed=()=>point()?.nodes.every(node=>italicAt(node)===italic);
    if (!confirmed()) {
      sel.removeAllRanges();sel.addRange(p.range);
      if (!selectedWord(job)) return changed;
      const range=p.range;
      const targetRange=new StaticRange({startContainer:range.startContainer,startOffset:range.startOffset,
        endContainer:range.endContainer,endOffset:range.endOffset});
      const intent=new InputEvent("beforeinput",{inputType:"formatItalic",bubbles:true,
        cancelable:true,composed:true,targetRanges:[targetRange]});
      if (t.root.dispatchEvent(intent)) {
        if (editingRoot(t.root)!==t.root || !selectedWord(job)) {
          last="Word changed the replacement selection";return changed;
        }
        if (!confirmed() && !document.execCommand("italic",false)) {
          collapseWord(job);last="Word did not accept italics";return changed;
        }
      }
      collapseWord(job);
    }
    undo=null;
    if (!atEnd() || !confirmed()) {last="Word did not confirm the styled edit";return true;}
    if (document.queryCommandState("italic")!==originalItalic) document.execCommand("italic",false);
    rememberStyle(job,original,originalItalic,cycle);
    last=cycle ? (italic ? "Italicized" : "Converted") : "Restored original formatting";
    job.done=true;
    return true;
  }

  function completeWord(root,e) {
    if ((!globalSettings.spelling && !globalSettings.contractions) || e.repeat || e.ctrlKey ||
        e.altKey || e.metaKey || e.getModifierState("AltGraph") ||
        (![" ",",",".",";",":","!","?","Enter","Tab"].includes(e.key)) ||
        (e.shiftKey && ![":","!","?"].includes(e.key))) return;
    const pos=rawCaret(root), spot=pos && textSpot(root,pos.node);
    if (!spot || !chosenFont(spot,pos.node)) return;
    const begin=Math.max(0,pos.at-128);
    const prefix=pos.node.substringData(begin,pos.at-begin);
    const match=prefix.match(/(?:^|\s)[([“‘"']*([A-Za-z]+(?:['’‑–-][A-Za-z]+)*)([)\].,;:!?"”’']*)$/u);
    if (!match || (begin && !match.index) || match[1].length>96 || match[1]==="ID") return;
    const [,word,suffix]=match, original=word+suffix;
    const start=pos.at-original.length;
    if (start===0 && /[\p{L}\p{N}_@/.-]/u.test(adjacent(pos.node,spot.paragraph,-1))) return;
    const next=pos.node.substringData(pos.at,1) || adjacent(pos.node,spot.paragraph,1);
    if (/[\p{L}\p{M}\p{N}_@/‑–-]/u.test(next)) return;
    const key=word.toLowerCase().replaceAll("’","'");
    const [misspellings, contractions]=keyJayaCompletions;
    const isContraction=Object.hasOwn(contractions,key);
    const table=isContraction ? contractions : misspellings;
    if (!(isContraction ? globalSettings.contractions : globalSettings.spelling) || !Object.hasOwn(table,key)) return;
    let output=table[key];
    if (word===word.toUpperCase()) output=output.toUpperCase();
    else if (word[0]===word[0].toUpperCase()) output=output[0].toUpperCase()+output.slice(1);
    if (output===word) return;
    apply({root,node:pos.node,begin:start,end:pos.at,original,output:output+suffix,font:chosenFont(spot,pos.node).first},"completion");
    undo=null; invalidateRepair(); // The delimiter and subsequent Backspace belong to Word.
  }

  function applyWordReply(now,reply) {
    if (!reply?.ok || !Array.isArray(reply.candidates)) {last="Dictionary unavailable";return;}
    const allowed=/^[\p{L}\p{M}]+(?:[ ‑–-][\p{L}\p{M}]+)*$/u;
    const keepSpelling=now.encoding==="plain" && !/^[0-9]/.test(now.token);
    const forms=keepSpelling ? [] : [...new Set(reply.candidates.filter(v=>typeof v==="string" && v.length>0 &&
      v.length<=256 && allowed.test(v)).map(v=>enc.encode(v,now.encoding)))].filter((v,i)=>v!==now.original || (i===0 && reply.candidates[0]===now.token));
    if (globalSettings.italics && reply.italic) {
      const originalItalic=italicAt(now.node);
      if (!originalItalic && forms[0]!==now.original && (!forms.length || now.original!==now.token || reply.current)) forms.unshift(now.original);
      if (forms.length) {
        const styles=forms.map(()=>true);
        forms.push(now.original); styles.push(originalItalic);
        lastHandled=styledEdit(now,forms[0],true,now.original,originalItalic,{forms,styles,next:1});
        if (lastHandled) return forms[0];
      }
      return;
    }
    if (!forms.length) {last="No matching word";return;}
    if (forms[0]!==now.original) forms.push(now.original);
    lastHandled=apply({...now,output:forms[0]},"word",now.original,{forms,next:1});
    if (lastHandled) return forms[0];
  }

  async function convertWord(t) {
    if (t.cycle) {
      const {forms,next} = t.cycle;
      if (t.cycle.styles) {
        if (undo.anchor) document.getSelection().collapse(t.node,t.at);
        lastHandled=styledEdit(t,forms[next],t.cycle.styles[next],undo.original,undo.originalItalic,
          {...t.cycle,next:(next+1)%forms.length});
      } else lastHandled=apply(t,"word",undo.original,{forms,next:(next+1)%forms.length});
      return;
    }
    if (!t.token && !t.scriptureLookup) {
      lastHandled=apply({...t,shortExpansion:true},"word");
      return;
    }
    // Recheck the live range and caret when the local dictionary replies.
    const request={target:t};
    lookup=request;
    try {
      request.response=chrome.runtime.sendMessage(t.scriptureLookup ?
        {type:"keyjaya-scripture",reference:t.original,autoItalics:globalSettings.italics} : {type:"keyjaya-word-candidates",token:t.token});
      const reply=await request.response;
      if (lookup!==request) return;
      lookup=null;
      if (globalSettings.paused || composing || document.hidden || editingRoot(t.root)!==t.root) return;
      const now=candidate(t.root,"word");
      if (!same(t,now)) {last="Word moved the target during Ctrl";return;}
      if (t.scriptureLookup) {
        if (!reply?.ok) {last="Unsupported scripture reference";return;}
        const encode=text=>enc.encode(text.replaceAll("\n","\u2028"),now.encoding);
        if (globalSettings.italics) {
          if (!reply.runs?.length) {last="Dictionary unavailable";return;}
          const scriptureRuns=reply.runs.map(([text,italic])=>[encode(text),italic]);
          const output=scriptureRuns.map(([text])=>text).join("");
          lastHandled=apply({...now,output,scriptureRuns,typingItalic:italicAt(now.node),shortExpansion:true},"word");
        } else if (reply.passage) lastHandled=apply({...now,output:encode(reply.passage),shortExpansion:true},"word");
      } else applyWordReply(now,reply);
    } catch {
      if (lookup===request) {lookup=null;last="Dictionary unavailable";}
    }
  }
  // Keep input in Word while an earlier conversion finishes. Only revisit the
  // word if both it and the user's complete suffix still match at this caret.
  function fastPoint(run) {
    const p=continuationPoint(run,run.word+run.typed);
    if (p || !run.style?.allowCapital || !/^[a-z]/.test(run.word)) return p;
    const capital=run.word[0].toUpperCase()+run.word.slice(1);
    const changed=continuationPoint(run,capital+run.typed);
    if (changed) run.word=capital;
    return changed;
  }
  function returnToTyping(run) {
    if (!run.restoring) return;
    const p=fastPoint(run);
    const at=run.anchor.offset+run.word.length;
    if (p && caretOffset(p.paragraph)===at) document.getSelection().collapse(p.node,p.end);
    run.restoring=false;
  }
  function clearFastTyping() {
    if (!fastTyping) return;
    clearTimeout(fastTyping.timer);
    returnToTyping(fastTyping);
    fastTyping=null;
  }
  async function finishFastTyping(run,revision) {
    const reply=run.lookup && await run.lookup.response.catch(()=>null);
    if (fastTyping!==run || run.revision!==revision || editingRoot(run.root)!==run.root) return;
    const p=fastPoint(run);
    if (!p || caretOffset(p.paragraph)!==run.anchor.offset+run.word.length+run.typed.length) {
      if (performance.now()<run.deadline) {
        run.timer=setTimeout(()=>void finishFastTyping(run,revision),40);return;
      }
      clearFastTyping();return;
    }
    const anchor=wordAnchor({root:run.root,font:run.anchor.font,original:run.word},p.paragraph,run.anchor.offset);
    const word=locateWord(anchor,run.word);
    if (!word) {clearFastTyping();return;}
    try {
      const target={root:run.root,font:anchor.font,node:word.node,at:word.end,begin:word.end,end:word.end,
        anchor,original:run.word};
      if (run.lookup) {
        run.restoring=true;
        document.getSelection().collapse(word.node,word.end);
        const {encoding,token}=run.lookup.target;
        run.word=applyWordReply({...target,encoding,token},reply) || run.word;
        run.lookup=null;
      } else if (word.nodes.some(node=>italicAt(node)!==run.style.italic)) {
        run.restoring=true;
        document.getSelection().collapse(word.node,word.end);
        const {italic,original,originalItalic,cycle}=run.style;
        styledEdit(target,run.word,italic,original,originalItalic,cycle);
      }
      const job=formatJob;
      if (job?.finished) {
        run.style=job;
        await job.finished;
      }
      if (fastTyping!==run || run.revision!==revision) return;
      if (job?.capitalized) run.word=job.output;
      returnToTyping(run);
      clearUprightGuard();
      nextTypingStyle=null;undo=null;
      const end=fastPoint(run);
      if (run.style?.italic && !run.style.originalItalic && end &&
          caretOffset(end.paragraph)===run.anchor.offset+run.word.length+run.typed.length) {
        const start=run.anchor.offset+run.word.length;
        const actual=end.paragraph.textContent.slice(start,start+run.typed.length);
        const anchor=wordAnchor({root:run.root,font:run.anchor.font,original:actual},end.paragraph,start);
        void checkContinuation(startContinuation(run.root,anchor,run.typed));
      }
    } finally {
      if (fastTyping===run && run.revision===revision) clearFastTyping();
    }
  }
  function trackFastKey(root,key) {
    if (!fastTyping) {
      const job=formatJob?.wordModel && formatJob.cycle ? formatJob : null;
      const target=lookup?.target?.token && lookup.target;
      if (!job && !(target && globalSettings.italics && /^[\s.,;:!?]$/u.test(key))) return false;
      const spot=target && textSpot(root,target.node);
      if (!job && (!spot || root!==target.root ||
          (!officeRun(spot) && !root.matches(".WACEditing.EditingSurfaceBody")))) return false;
      const anchor=job?.anchor || target.anchor || wordAnchor(target,spot.paragraph);
      const word=job?.output || target.original;
      const point=locateWord(anchor,word);
      if (!point || (caretOffset(point.paragraph)!==anchor.offset+word.length && !(job && selectedWord(job)))) return false;
      fastTyping={root,anchor:{...anchor,typing:true},word,typed:"",revision:0,style:job,lookup};
    }
    const run=fastTyping;
    stopWordCommand();
    returnToTyping(run);
    clearUprightGuard();clearContinuation();nextTypingStyle=null;lookup=null;undo=null;
    if (run.root!==root || !document.getSelection()?.isCollapsed) {
      clearFastTyping();return false;
    }
    run.typed+=key;
    run.deadline=performance.now()+750;
    const revision=++run.revision;
    clearTimeout(run.timer);
    run.timer=setTimeout(()=>void finishFastTyping(run,revision),180);
    return true;
  }
  async function convertPassage(target, current) {
    last = "Converting selected passage";
    const passageFont = (run,node) => familyOf(run,node) || familyOf(target.root,node);
    let result;
    try {result=await KeyJayaPassage.convert(target,effectiveMode(),textSpot,passageFont,adjacent,current,globalSettings.italics);}
    catch {result="Word did not confirm the passage edit";current.phase="unavailable";}
    if (current===KeyJayaPassage.status()) {last=result;lastHandled=result==="Passage converted" || result==="Sent passage to Word";}
  }

  function cancel() {KeyJayaPassage.clear("focus-or-input-change");clearContinuation();clearUprightGuard();stopWordCommand();clearFastTyping();nextTypingStyle=null;invalidateRepair(); lookup=null; pending = null; undo = null; heldShortcut = null;}

  window.addEventListener("keydown",e => {
    if (!e.isTrusted) return;
    const ticket=expectedFormatKey;
    if (ticket && !ticket.key && performance.now()<ticket.expires &&
        ((e.code==="ControlLeft" && ["select-word","select-paragraph-start","italic","history"].includes(ticket.command)) ||
         (e.code==="ShiftLeft" && ["select-word","extend-left","select-paragraph-start","trim-right"].includes(ticket.command)))) {
      ticket.modifiers.add(e.code);
      return;
    }
    if (e.key==="Shift" || e.key==="Control") writerModifiers.add(e.code);
    if (ticket && !ticket.key && performance.now()<ticket.expires && !e.altKey && !e.metaKey &&
        ((ticket.command==="history" && e.ctrlKey && !e.shiftKey && e.code==="KeyZ") ||
         (ticket.command==="remove-selection" && !e.ctrlKey && !e.shiftKey && e.key==="Backspace") ||
         (ticket.command==="italic" && e.ctrlKey && !e.shiftKey && (e.code==="KeyI" || e.key.toLowerCase()==="i")) ||
         (ticket.command==="select-word" && e.ctrlKey && e.shiftKey && e.key==="ArrowLeft") ||
         (ticket.command==="select-paragraph-start" && e.ctrlKey && e.shiftKey && e.key==="ArrowUp") ||
         (ticket.command==="trim-right" && !e.ctrlKey && e.shiftKey && e.key==="ArrowRight") ||
         (ticket.command==="extend-left" && !e.ctrlKey && e.shiftKey && e.key==="ArrowLeft") ||
         (ticket.command==="collapse-end" && !e.ctrlKey && !e.shiftKey && e.key==="ArrowRight"))) {
      if (formatJob!==ticket.job || jobRoot(ticket.job,e.target)!==ticket.job.root || !ticket.valid()) {
        e.preventDefault();e.stopImmediatePropagation();
        ticket.key=e.code;
      } else {
        ticket.key=e.code;
        if (ticket.command==="italic" && ticket.job.resetting) ticket.job.resetDelivered=true;
      }
      return;
    }
    if (e.repeat && heldShortcut===e.code) {e.preventDefault();e.stopImmediatePropagation();return;}
    if (e.key==="Shift" && formatJob) {pending=null;return;}
    const root=editingRoot(e.target) || ((wordMatch(e) || e.key==="Backspace") && KeyJayaPassage.clipboardOwner(e.target));
    const generatedCtrl=ticket?.key && ticket.modifiers.has("ControlLeft") &&
      !writerModifiers.has("ControlLeft") && !writerModifiers.has("ControlRight");
    const generatedShift=ticket?.key && ticket.modifiers.has("ShiftLeft") &&
      !writerModifiers.has("ShiftLeft") && !writerModifiers.has("ShiftRight");
    if (root && !globalSettings.paused && !composing && !e.isComposing && e.keyCode!==229 &&
        [...e.key].length===1 && !e.metaKey && !e.altKey && (!e.ctrlKey || generatedCtrl) && !letterMatch(e) && !wordMatch(e)) {
      const key=generatedShift ? (e.getModifierState("CapsLock") ? e.key.toUpperCase() : e.key.toLowerCase()) : e.key;
      const restore=formatJob;
      if (restore?.expansionUndo && restore.root===root &&
          (selectedSuffixLength(restore)>=0 || restore.revealPage?.() || restore.deleting &&
           anchoredParagraph(restore.anchor)?.contains(document.getSelection().focusNode))) {
        // Word may still be selecting the proofed suffix when the next letter
        // arrives. Commit it after the restored trigger, at the same caret.
        restore.following+=key;
        e.preventDefault();e.stopImmediatePropagation();
        restore.finishIfDeleted();
        return;
      }
      let tracked=trackFastKey(root,key);
      if (!tracked && continuation && (generatedCtrl || generatedShift)) {
        stopWordCommand();
        followTyping(null,root,e,key,generatedCtrl);
        tracked=!!continuation;
      }
      if (tracked) {
        // A physical letter can arrive inside the formatter's Ctrl chord.
        // Commit it here so Word cannot interpret, for example, "a" as Select All.
        if ((e.ctrlKey || key!==e.key) && document.execCommand("insertText",false,key)) {
          e.preventDefault();e.stopImmediatePropagation();
        }
        return;
      }
    }
    stopWordCommand();
    if (e.key!=="Shift") clearFastTyping();
    invalidateRepair(); lookup=null;
    if (wordMatch(e)) {gestureSeen=tapWord() ? ctrlName()+" down" : "Custom word shortcut"; lastHandled=false;typingReport="";}
    else if (letterMatch(e)) {gestureSeen=letterName(); lastHandled=false;}
    if (globalSettings.paused) {last="Paused";cancel();return;}
    if (!root || composing || e.isComposing || e.keyCode === 229) { cancel(); return; }
    if (e.key === "Backspace" && !e.repeat && !e.ctrlKey && !hasOtherMod(e) && KeyJayaPassage.undo(root,valid=>{
      const job={root,historyUndo:true,passage:true};
      formatJob=job;
      void sendWordCommand(job,"history",valid).then(ok=>{
        if (formatJob===job) {
          formatJob=null;
          last=ok ? "Sent undo to Word" : "Use Word’s Ctrl+Z to undo";
        }
      });
    })) {
      heldShortcut = e.code;
      e.preventDefault(); e.stopImmediatePropagation();
      return;
    }
    if (!["Control", "Shift", "Alt", "Meta"].includes(e.key)) KeyJayaPassage.clear();
    followTyping(uprightGuard,root,e);
    if (uprightGuard && e.key!=="Shift") {
      const guard=uprightGuard;
      clearUprightGuard();
      if (e.key.length===1 && !e.ctrlKey && !e.altKey && !e.metaKey && atTypingBoundary(guard)) {
        const button=nearbyItalicButton();
        if (button?.on) {
          button.control.click();
          typingReport="ribbon-command";
        }
      }
    }
    if (nextTypingStyle && e.key!=="Shift") {
      // Word has restored its insertion style via its own command. A later
      // proofing redraw can reset Chromium's caret formatting. Synchronize
      // that collapsed typing position just before the next printable key.
      const hint=nextTypingStyle;nextTypingStyle=null;
      if (hint.root===root && e.key.length===1 && !e.ctrlKey && !e.altKey && !e.metaKey) {
        const p=locateWord(hint.anchor,hint.output);
        if (p && caretOffset(p.paragraph)===hint.anchor.offset+hint.output.length &&
            document.queryCommandState("italic")!==hint.italic) document.execCommand("italic",false);
      }
    }
    if (e.code === otherCtrl()) { otherCtrlHeld = true; pending=null; return; }
    if (e.code === globalSettings.wordKey && e.key === "Control" && !otherCtrlHeld && !hasOtherMod(e)) {
      if (e.repeat) { pending = null; return; }
      wordCaret=caretDescription(root);
      const selection = KeyJayaPassage.shortcutSelection(root);
      // Measure the physical tap. Word can spend longer than the tap limit
      // laying out a selection before the queued release reaches this listener.
      pending = {selection,t:selection || !editingRoot(e.target) ? null : candidate(root,"word"),time:e.timeStamp,
        selectedCount:selection?.count ?? (document.getSelection().isCollapsed ? 0 : null)}; gestureSeen = ctrlName()+" down";
      return;
    }
    pending = null;
    if (!tapWord() && wordMatch(e) && !e.repeat) {
      wordCaret=caretDescription(root);
      const selection = KeyJayaPassage.shortcutSelection(root);
      const current=KeyJayaPassage.beginReport(selection?.count ?? (document.getSelection().isCollapsed ? 0 : null),selection?.source);
      if (selection) {
        heldShortcut=e.code;e.preventDefault();e.stopImmediatePropagation();
        void convertPassage(selection,current);return;
      }
      const target=editingRoot(e.target) && candidate(root,"word");
      if (target) {
        heldShortcut=e.code; e.preventDefault();e.stopImmediatePropagation();
        void convertWord(target);
        return;
      }
    }
    if (["Control","Shift","Meta","Alt"].includes(e.key)) return;
    const old = undo;
    if (letterMatch(e)) {
      gestureSeen = letterName();
      const t = !e.repeat && candidate(root,"letter");
      if (t && apply(t,"letter",old?.kind === "letter" && mayUndo(old,root) ? old.original : null)) {
        lastHandled = true; heldShortcut = e.code; e.preventDefault(); e.stopImmediatePropagation(); return;
      }
    }
    if (e.key==="Backspace" && !e.ctrlKey && !hasOtherMod(e) && !e.repeat && old?.cycle?.styles && mayUndo(old,root) &&
        (old.original!==old.output || old.originalItalic!==italicAt(ownedCaret(old,root).node))) {
      const pos=ownedCaret(old,root);
      if (old.anchor) document.getSelection().collapse(pos.node,pos.at);
      if (styledEdit({root,node:pos.node,at:pos.at,begin:Math.max(0,pos.at-old.output.length),end:pos.at,
          anchor:old.anchor,original:old.output,font:old.font},old.original,old.originalItalic,old.original,old.originalItalic,null)) {
        e.preventDefault(); e.stopImmediatePropagation(); return;
      }
    }
    if (e.key === "Backspace" && !e.ctrlKey && !hasOtherMod(e) && !e.repeat && !old?.cycle?.styles && old?.original!==old?.output) {
      const pos=ownedCaret(old,root), page=!pos && pagedPassage(old,root);
      if (page) {
        startExpansionUndo(page,old.output,old.original,1,()=>!!pagedPassage(old,root));
        e.preventDefault();e.stopImmediatePropagation();return;
      }
      if (pos && apply({root,node:pos.node,anchor:old.anchor,begin:Math.max(0,pos.at-old.output.length),end:pos.at,
        original:old.output,output:old.original,font:old.font},"undo")) {
        e.preventDefault(); e.stopImmediatePropagation(); return;
      }
    }
    undo = null; heldShortcut = null;
    completeWord(root,e);
  },true);
  window.addEventListener("keyup",e => {
    if (!e.isTrusted) return;
    writerModifiers.delete(e.code);
    const ticket=expectedFormatKey;
    if (ticket && (ticket.modifiers.delete(e.code) || ticket.key===e.code)) {
      if (ticket.key===e.code) ticket.keyUp=true;
      if (ticket.closed && ticket.keyUp && !ticket.modifiers.size) expectedFormatKey=null;
      return;
    }
    if (e.code === otherCtrl()) otherCtrlHeld = false;
    const p = pending; pending = null;
    if (e.code === globalSettings.wordKey && p) {
      gestureSeen = ctrlName()+" tap";
    }
    if (!globalSettings.paused && e.code === globalSettings.wordKey && e.key === "Control" && p && !hasOtherMod(e) && !composing && !e.isComposing &&
        e.timeStamp-p.time <= tapMs) {
      gestureSeen = ctrlName()+" tap";
      const current=KeyJayaPassage.beginReport(p.selectedCount,p.selection?.source);
      if (!(p.selection || p.t) || (editingRoot(e.target) || KeyJayaPassage.clipboardOwner(e.target))!==(p.selection || p.t).root) {
        if (p.selection) last="Selection moved";
        return;
      }
      if (p.selection) {void convertPassage(p.selection,current);return;}
      const now = candidate(p.t.root,"word");
      if (same(p.t,now)) void convertWord(now);
      else if (now) last="Word moved the target during Ctrl";
      // Word must still receive the modifier release used by its shortcuts.
    }
    if (heldShortcut===e.code) { heldShortcut=null; e.preventDefault(); e.stopImmediatePropagation(); }
  },true);
  window.addEventListener("beforeinput",e=>{
    const run=continuation;
    if (!run || !e.isTrusted || e.isComposing || e.defaultPrevented || e.inputType!=="insertText" ||
        !run.key || e.data!==run.key || editingRoot(e.target)!==run.root) return;
    run.key=null;
    if (!document.queryCommandState("italic")) return;
    // Word can synchronize Chromium's insertion style during keydown, after
    // the earlier caret check. Use the actual insertion event for this key.
    const before=run.typed.slice(0,-e.data.length);
    const p=before ? continuationPoint(run,before)?.paragraph : anchoredParagraph(run.anchor);
    if (p && caretOffset(p)===run.anchor.offset+before.length) document.execCommand("italic",false);
  },true);
  for (const event of ["input","beforeinput","wheel","touchstart","dragstart"]) window.addEventListener(event,()=>{invalidateRepair();lookup=null;pending=null;},true);
  window.addEventListener("pointerdown",cancel,true);
  window.addEventListener("blur",e=>{
    if (KeyJayaPassage.preparingWordFocus(e)) return;
    // An asynchronous rich paste may return focus from Word's clipboard
    // surface to the editor after the selection job has already finished.
    const scriptureRoot=formatJob?.scriptureSelection ? formatJob.root :
      typeof undo?.anchor?.referenceItalic==="boolean" && undo.root;
    const passageRoot=KeyJayaPassage.modelRoot();
    const root=scriptureRoot || passageRoot || formatJob?.root || uprightGuard?.job.root;
    if (e.target!==window && root) {
      queueMicrotask(()=>{
        if (!document.hasFocus() || (editingRoot(root)!==root &&
            !((scriptureRoot || passageRoot) && KeyJayaPassage.clipboardOwner(document.activeElement)===root))) cancel();
      });
      return;
    }
    writerModifiers.clear();otherCtrlHeld=false;composing=false;cancel();
  },true);
  window.addEventListener("compositionstart",()=>{composing=true;cancel();},true);
  window.addEventListener("compositionend",()=>{composing=false;},true);
  document.addEventListener("visibilitychange",()=>{if(document.hidden)cancel();});
  document.addEventListener("selectionchange",()=> {
    if (lookup && !same(lookup.target,candidate(lookup.target.root,"word"))) lookup=null;
    if (undo && !undo.anchor && !mayUndo(undo,undo.root)) undo=null;
  });

  let leaseTimer=0, requestedLease=false, leaseQueued=false,lastPulse=0,lastDetected="unknown",lastEffective="unknown";
  function pulseLease() {
    // A recognized editable document, with a native text paragraph or Word run.
    // The native host additionally verifies compositor focus. Never claim a
    // toolbar, embedded app input proxy, or a selected unrelated outer frame.
    const focus=document.activeElement, root=editingRoot(focus) || KeyJayaPassage.clipboardOwner(focus);
    const sel=document.getSelection(), anchor=sel?.anchorNode;
    // Use the very same text position as candidate(). A paragraph element is
    // a valid DOM caret container but its parent is not the word's font run.
    const selectedTarget=formatJob && !formatJob.historyUndo && formatJob.root===root && ((formatJob.scriptureSelection || formatJob.continuation || formatJob.expansionUndo)
      ? selectedSuffixLength(formatJob)>0 : selectedWord(formatJob)) && formattingWord(formatJob);
    const node=root && (selectedTarget?.node || (sel?.isCollapsed ? rawCaret(root)?.node : KeyJayaPassage.firstText(root,sel)));
    const editableSpot=node && textSpot(root,node,true);
    const projected=!editableSpot && root && KeyJayaPassage.projectedFontNode(root);
    const projectedRun=projected?.parentElement?.closest(".TextRun,.Paragraph,p");
    const detected=(editableSpot ? familyOf(editableSpot.run,node) :
      projectedRun && familyOf(projectedRun,projected))?.mode || "unknown";
    const effective=effectiveMode()==="auto" ? detected : effectiveMode();
    const passageUndo=root && (KeyJayaPassage.modelRoot()===root || (formatJob?.historyUndo && formatJob.root===root));
    const wants=!!(root && !document.hidden && (passageUndo || projected || selectedTarget || (editableSpot && anchor && root.contains(anchor) &&
      !parent(anchor)?.closest("[contenteditable=false],button,input,textarea,[role=toolbar]"))));
    if (wants) watchTriggers();
    clearTimeout(leaseTimer); leaseTimer=0;
    const now=performance.now();
    if (wants!==requestedLease || (wants && (detected!==lastDetected || effective!==lastEffective || now-lastPulse>=590))) {
      chrome.runtime.sendMessage(wants ? {type:"keyjaya-word-focus",focused:true,detected,effective} : {type:"keyjaya-word-focus",focused:false}).catch(()=>{});
      lastPulse=now;lastDetected=detected;lastEffective=effective;
    }
    requestedLease=wants;
    if (wants) leaseTimer=setTimeout(pulseLease,Math.max(10,600-(now-lastPulse)));
  }
  function scheduleLease() {
    if (leaseQueued) return;
    leaseQueued=true;queueMicrotask(()=>{leaseQueued=false;pulseLease();});
  }
  for (const name of ["focus","blur","focusin","focusout","pageshow","pagehide"])
    window.addEventListener(name,scheduleLease,true);
  document.addEventListener("visibilitychange",scheduleLease);
  document.addEventListener("selectionchange",scheduleLease);
  const initialRevision=modeRevision;
  chrome.runtime.sendMessage({type:"keyjaya-frame-mode"}).then(r=>{
    if (modeRevision===initialRevision && r?.ok) {setGlobal(r.settings);selectMode(r.mode);}
  }).catch(()=>{});
  // The popup receives only structural flags. Never return text, browser
  // addresses, node IDs, titles, or the contents of a Microsoft document.
  chrome.runtime.onMessage.addListener((msg,sender,reply) => {
    if (sender?.id !== chrome.runtime.id) return;
    if (msg?.type === "keyjaya-word-probe") {reply({supported:true});return;}
    if (msg?.type==="keyjaya-probe-ribbon" && !sender.tab) {
      const button=italicButton();
      watchItalicButton(button?.control || null);
      if (button) reply({pressed:button.on});
      return;
    }
    if (msg?.type==="keyjaya-recheck-typing-style" && !sender.tab) {
      ribbonEnabled();
      return;
    }
    if (msg?.type === "keyjaya-global-settings" && !sender.tab) {setGlobal(msg.settings);reply({ok:true});return;}
    if (msg?.type === "keyjaya-mode-changed" && !sender.tab && modes.has(msg.mode)) {
      selectMode(msg.mode);reply({ok:true});return;
    }
    if (msg?.type !== "keyjaya-diagnostics" || typeof msg.nonce !== "string") return;
    const selected = document.getSelection(), focus = document.activeElement;
    const root = parent(selected?.anchorNode)?.closest(selector) || document.querySelector(selector);
    const passage = KeyJayaPassage.selection(root);
    const caret = passage ? {node:KeyJayaPassage.firstText(root,selected)} : root && rawCaret(root), spot = caret && textSpot(root,caret.node,!!passage || effectiveMode()!=="auto");
    const autoFont = spot && familyOf(spot.run,caret.node)?.mode;
    const ignored = !!(root?.editContext || focus?.editContext || root?.getAttribute("aria-readonly") === "true");
    const canEdit = !!(root?.isContentEditable && !ignored && spot && root.contains(focus));
    const host = location.hostname === "onedrive.live.com" ? "OneDrive" : /(?:^|\.)word-edit\.officeapps\.live\.com$/.test(location.hostname) ? "Word editor" : location.protocol === "https:" ? "Word" : "related frame";
    const focusKind = focus?.editContext ? "EditContext" : focus?.isContentEditable ? "contenteditable" :
      focus?.matches("textarea,input") ? "form input" : focus?.matches("canvas") ? "canvas" :
      focus?.matches("iframe") ? "child frame" : "other";
    const inEditor = !!(root && root.contains(selected?.anchorNode));
    chrome.runtime.sendMessage({type:"keyjaya-status",nonce:msg.nonce,found:!!root,
      editable:!!root?.isContentEditable, runs:!!root?.querySelector(".TextRun .NormalTextRun"),
      inEditor, markedRun:!!spot?.normal.closest(".TextRun .NormalTextRun"), focusKind, canEdit,
      usableCaret:!!(canEdit && modeReady && !globalSettings.paused && (effectiveMode() !== "auto" || autoFont)),
      mode, globalMode:globalSettings.mode,effectiveMode:effectiveMode(),paused:globalSettings.paused,wordCaret,
      wordKey:globalSettings.wordKey,letterKey:globalSettings.letterKey,source:effectiveMode() === "auto" ? "auto" : "manual", host,
      editorial:receivedSettings ? (globalSettings.italics ? "on" : "off") : "pending",
      handled:lastHandled,typingReport,passageCheck:KeyJayaPassage.status(), editContext:!!(root?.editContext||focus?.editContext),
      font:autoFont ? (autoFont === "balaram" ? "Balaram legacy" : "Unicode") : "Unknown", gesture:gestureSeen, last}).catch(()=>{});
  });
})();
