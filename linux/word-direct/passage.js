// Build a single native editor transaction from the visible, selected Word runs.
// Only text and presentation properties are copied into the insertion fragment.
"use strict";
globalThis.KeyJayaPassage = (() => {
  const blocked = 'a,del,ins,button,input,textarea,select,img,canvas,svg,math,table,ul,ol,hr,iframe,object,[contenteditable=false],[hidden],[inert],[aria-hidden=true],[role=toolbar],[role=dialog]';
  const characterStyles = ["fontSize", "fontWeight", "fontStyle", "color", "backgroundColor",
    "textDecorationLine", "verticalAlign", "letterSpacing"];
  let lastEdit = null, modelEdit = null, generation = 0;
  const wordParts = /[\p{L}\p{M}\p{N}_]+/gu;
  const passageTokens = /(?<![\p{L}\p{M}\p{N}_])[\p{L}\p{M}]+(?:[‑–-][\p{L}\p{M}]+)+(?![\p{L}\p{M}\p{N}_])|[\p{L}\p{M}\p{N}_]+/gu;
  const wordChar = /[\p{L}\p{M}\p{N}_]/u;
  function paragraphLocation(node) {
    return {node, parent:node.parentNode, next:node.nextSibling,
            id:node.getAttribute("paraid"), eid:node.getAttribute("paraeid")};
  }
  function point(root, node, offset) {
    const el = node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement;
    const paragraph = el?.closest(".Paragraph,p");
    if (!paragraph || !root.contains(paragraph)) return {node,offset};
    const prefix = document.createRange();
    prefix.selectNodeContents(paragraph);
    prefix.setEnd(node,offset);
    return {node,offset,paragraph:paragraphLocation(paragraph),position:prefix.toString().length};
  }
  function sameParagraph(a,b) {
    if (!a || !b) return false;
    if (a.node===b.node) return true;
    // Paginated views may reuse a paragraph ID. A replacement must occupy
    // the original place within the same live container as well.
    return !a.node.isConnected && a.parent===b.parent && a.next===b.next &&
      !!a.id && !!a.eid && a.id===b.id && a.eid===b.eid;
  }
  function samePoint(a,b) {
    if (a.paragraph || b.paragraph)
      return sameParagraph(a.paragraph,b.paragraph) && a.position===b.position;
    return a.node===b.node && a.offset===b.offset;
  }
  function visibleParagraphs(scope) {
    return Array.from(scope.querySelectorAll(".Paragraph,p")).filter(p=>
      p.isContentEditable && !p.closest(".EOP,.Padding,"+blocked));
  }
  function selection(root, countParagraphs=false) {
    const sel = document.getSelection();
    if (!root || !sel || sel.rangeCount !== 1 || sel.isCollapsed ||
        !root.contains(sel.anchorNode) || !root.contains(sel.focusNode)) return null;
    const r = sel.getRangeAt(0);
    const target={root, start:point(root,r.startContainer,r.startOffset), end:point(root,r.endContainer,r.endOffset),
                  text:r.toString()};
    if (countParagraphs) {
      const common=r.commonAncestorContainer;
      const el=common.nodeType===Node.ELEMENT_NODE ? common : common.parentElement;
      const paragraph=el.closest(".Paragraph,p");
      target.count=paragraph && root.contains(paragraph) && !el.closest(blocked) ? 1 :
        visibleParagraphs(el).filter(p=>r.intersectsNode(p)).length;
    }
    return target;
  }
  // Word's page view paints its logical range independently of Blink's caret.
  // Never use a search hit, a remote cursor, or text from another document.
  const pageParagraph=".ParaWrappingDiv > .Paragraph[paraid][paraeid]";
  const hiddenView=".HiddenParagraph,.ClipboardView,[hidden],[inert]";
  const clipboardSelector='.WACEditing[id$="_ClipboardElement"]';
  function renderedPage(p) {
    // Word may hide the page copy from screen readers while painting it on screen.
    return !p.closest(hiddenView+","+clipboardSelector) && p.checkVisibility({checkOpacity:true,checkVisibilityCSS:true});
  }
  function unsupportedFragment(fragment) {
    return [...fragment.querySelectorAll(blocked)].some(el=>!el.closest(".EOP,.Padding"));
  }
  function wordSurfaces(root) {
    if (!root?.id.endsWith("_EditingElement") ||
        !(root.id==="WACViewPanel_EditingElement" || root.matches(".WACEditing.EditingSurfaceBody"))) return null;
    const prefix=root.id.slice(0,-"_EditingElement".length);
    const panel=document.getElementById(prefix);
    const owner=panel?.contains(root) ? panel : document;
    const clip=document.getElementById(prefix+"_ClipboardElement");
    return {owner,clipboard:clip?.matches(clipboardSelector) && owner.contains(clip) ? clip : null};
  }
  let preparingCopy=null;
  function preparingWordFocus(event) {
    if (!preparingCopy || event.target===window) return false;
    const within=node=>node instanceof Node && (preparingCopy.root.contains(node) ||
      preparingCopy.clipboard?.contains(node));
    return within(event.target) && (!event.relatedTarget || within(event.relatedTarget));
  }
  function clipboardOwner(node) {
    const el=node?.nodeType===Node.ELEMENT_NODE ? node : node?.parentElement;
    const clipboard=el?.closest(clipboardSelector);
    if (!clipboard?.contains(document.activeElement) || !document.hasFocus()) return null;
    const root=document.getElementById(clipboard.id.replace(/_ClipboardElement$/,"_EditingElement"));
    return root?.isContentEditable && !root.editContext && root.getAttribute("aria-readonly")!=="true" &&
      wordSurfaces(root)?.clipboard===clipboard ? root : null;
  }
  function clippedRange(p,r) {
    const part=document.createRange();
    part.selectNodeContents(p);
    if (p.contains(r.startContainer)) part.setStart(r.startContainer,r.startOffset);
    if (p.contains(r.endContainer)) part.setEnd(r.endContainer,r.endOffset);
    return part;
  }
  function projectedText(p,r) {
    const text=visibleText(r.cloneContents());
    // A lone placeholder BR in an otherwise empty paragraph represents the
    // paragraph itself. The separator is added when paragraphs are joined.
    return text==="\n" && visibleText(p)==="\n" && p.querySelector("br") ? "" : text;
  }
  function clipboardProjection(root,owner,clipboard,range) {
    const ps=[...clipboard.querySelectorAll(".Paragraph,p")].filter(p=>range.intersectsNode(p));
    const target={root,owner,source:"clipboard",projected:true,count:ps.length,parts:[]};
    if (!ps.length || ps.some(p=>p.querySelector("p,.Paragraph"))) return target;
    // The browser range is authoritative only inside Word's dedicated export
    // view. Headers, tables and objects cannot be serialized as paragraphs.
    const fragment=range.cloneContents();
    if (unsupportedFragment(fragment) || ps.some(p=>p.closest("table,ul,ol"))) return target;
    const common=range.commonAncestorContainer;
    if (common.nodeType===Node.ELEMENT_NODE && !common.closest(".Paragraph,p")) {
      const text=document.createTreeWalker(common,NodeFilter.SHOW_TEXT);
      while (text.nextNode()) {
        const n=text.currentNode;
        if (range.intersectsNode(n) && n.data.trim() && !n.parentElement.closest(".Paragraph,p")) return target;
      }
    }
    for (const p of ps) {
      const r=clippedRange(p,range);
      target.parts.push({p,r,key:pageKey(p) || p,text:projectedText(p,r),
        left:edgeLength(p,r.startContainer,r.startOffset,true),right:edgeLength(p,r.endContainer,r.endOffset,false)});
    }
    target.complete=true;
    return target;
  }
  function wordProjection(root, validatingPage=false) {
    const sel=document.getSelection();
    const surfaces=wordSurfaces(root);
    if (!surfaces) return null;
    const {owner,clipboard}=surfaces;
    const inClipboard=clipboard?.contains(sel?.focusNode) && clipboard.contains(sel.anchorNode);
    if (!(root.contains(document.activeElement) || clipboard?.contains(document.activeElement))) return null;
    if (inClipboard && !sel.isCollapsed && sel.rangeCount===1 && !validatingPage)
      return clipboardProjection(root,owner,clipboard,sel.getRangeAt(0));
    if (!inClipboard && (!sel?.isCollapsed || !root.contains(sel.focusNode))) return null;
    const endpoint=sel.focusNode.nodeType===Node.ELEMENT_NODE ? sel.focusNode : sel.focusNode.parentElement;
    const caret=endpoint?.closest(".Paragraph,p");
    const caretKey=caret && pageKey(caret);
    const inEditor=root.querySelector(".Selected");
    if (!inEditor && !owner.querySelector(".ParaWrappingDiv .Selected,.ParaWrappingDiv.Selected")) return null;
    let paragraphs=[...owner.querySelectorAll(pageParagraph)].filter(p=>
      !root.contains(p) && renderedPage(p) && !p.closest("[contenteditable=true]"));
    const marked=p=>p.matches(".Selected") || p.parentElement.matches(".Selected") || p.querySelector(".Selected");
    const nativePaint=inEditor && !paragraphs.some(marked);
    if (nativePaint) paragraphs=visibleParagraphs(root);
    const first=paragraphs.findIndex(marked), end=paragraphs.findLastIndex(marked);
    if (first<0) return null;
    const span=paragraphs.slice(first,end+1);
    if (!nativePaint && !inClipboard && owner===document && !span.some(p=>pageKey(p)===caretKey)) return null;
    const target={root,owner,source:nativePaint ? "editor" : "page",projected:true,count:span.filter(marked).length,parts:[]};
    const keys=new Set();
    for (const [i,p] of span.entries()) {
      const key=pageKey(p) || p;
      // Split pages can repeat a paragraph ID. Never paste a partial projection.
      const body=visibleText(p);
      const empty=!body || (body==="\n" && p.querySelector("br"));
      const emptyMiddle=i>0 && i<end-first && empty;
      if ((!marked(p) && !emptyMiddle) || keys.has(key)) return target;
      keys.add(key);
      const r=document.createRange(), text=document.createTreeWalker(p,NodeFilter.SHOW_TEXT);
      let start=null,last=null,closed=false;
      while (text.nextNode()) {
        const n=text.currentNode, el=n.parentElement;
        if (!n.length || el.closest(".EOP,.Padding")) continue;
        const selected=el.closest(".Selected");
        if (!selected || !p.parentElement.contains(selected)) {if (start) closed=true;continue;}
        if (closed || !el.closest(".TextRun") || el.closest(".FindHit,.FindHitSelected")) return target;
        start??=n;last=n;
      }
      if (start) {r.setStart(start,0);r.setEnd(last,last.length);}
      else if (emptyMiddle || (empty && marked(p))) r.selectNodeContents(p);
      else return target;
      const left=edgeLength(p,r.startContainer,r.startOffset,true),right=edgeLength(p,r.endContainer,r.endOffset,false);
      if ((i && left) || (i<span.length-1 && right)) return target;
      const fragment=r.cloneContents();
      if (unsupportedFragment(fragment)) return target;
      target.parts.push({p,key,r,left,right,text:projectedText(p,r)});
    }
    target.count=target.parts.length;target.complete=true;
    return target;
  }
  function shortcutSelection(root) {
    if (root && clipboardOwner(document.activeElement)===root) return wordProjection(root);
    return selection(root,true) || wordProjection(root);
  }
  // Keep the range's visible coordinates before Word paints a keyboard
  // selection or moves focus into its separate clipboard editing surface.
  function scriptureBounds(root,p,r) {
    return {root,key:pageKey(p) || p,
      right:edgeLength(p,r.endContainer,r.endOffset,false),body:visibleText(p)};
  }
  function scriptureHighlight(bounds,text) {
    const target=wordProjection(bounds.root,true) || wordProjection(bounds.root);
    if (!target) return null;
    if (!target.complete || target.parts.length!==1) return -1;
    const part=target.parts[0];
    const original=text.replaceAll("\u00a0"," ");
    if (part.key!==bounds.key || !part.text || !original.endsWith(part.text)) return -1;
    if (part.right===bounds.right && visibleText(part.p)===bounds.body) return part.text.length;
    // Some Word builds export just the selected suffix, with no surrounding
    // text. Its paragraph ID and a unique original position must still agree.
    const start=bounds.body.length-bounds.right-original.length;
    if (target.source==="clipboard" && !part.left && !part.right &&
        bounds.body.indexOf(original)===start && bounds.body.lastIndexOf(original)===start)
      return part.text.length;
    return -1;
  }
  function projectedFontNode(root) {
    const projection=wordProjection(root);
    const n=projection?.parts.find(part=>part.r.startContainer.nodeType===Node.TEXT_NODE)?.r.startContainer;
    return n || null;
  }
  function sameProjection(a,b) {
    return b?.complete && a.complete && a.source===b.source && a.parts.length===b.parts.length && a.parts.every((v,i)=>{
      const w=b.parts[i];
      return v.key===w.key && v.left===w.left && v.right===w.right && v.text===w.text;
    });
  }
  function firstText(root, sel) {
    if (!root || !sel?.rangeCount || sel.isCollapsed) return null;
    const r = sel.getRangeAt(0), ancestor = r.commonAncestorContainer;
    if (!root.contains(ancestor)) return null;
    const editableText = node => node.length && node.parentElement.isContentEditable &&
      root.contains(node.parentElement.closest(".Paragraph,p"));
    if (ancestor.nodeType === Node.TEXT_NODE) return editableText(ancestor) ? ancestor : null;
    const walker = document.createTreeWalker(ancestor,NodeFilter.SHOW_ELEMENT|NodeFilter.SHOW_TEXT,{
      acceptNode(node) {
        if (!r.intersectsNode(node)) return NodeFilter.FILTER_REJECT;
        if (node.nodeType === Node.TEXT_NODE) return editableText(node) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
        return node.matches(".EOP,.Padding,"+blocked) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_SKIP;
      }
    });
    return walker.nextNode();
  }
  function matches(target) {
    const now = selection(target.root);
    return now && samePoint(target.start,now.start) && samePoint(target.end,now.end) && target.text===now.text;
  }
  function clear(reason="intervening-gesture") {
    if (modelEdit && report?.undoState==="armed") report.undoState=reason;
    generation++;
    lastEdit?.observer.disconnect();
    lastEdit = null;
    modelEdit = null;
  }
  function readPassage(root, range, mode, textSpot, familyOf, adjacent, page=false) {
    const common = range.commonAncestorContainer;
    if (!root.contains(common)) return null;
    const ancestor = common.nodeType === Node.TEXT_NODE ? common.parentElement : common;
    const blocks = new Map();
    const runs = [];
    let pending = null;
    function flushRun() {
      if (!pending) return;
      pending.span.textContent = pending.text;
      runs.push(pending);
      pending = null;
    }
    function block(p) {
      if (!blocks.has(p)) {
        const out = document.createElement("p");
        const style = getComputedStyle(p);
        for (const key of ["textAlign", "direction", "lineHeight", "marginTop", "marginBottom", "textIndent"])
          out.style[key] = style[key];
        blocks.set(p, out);
      }
      return blocks.get(p);
    }
    const walker = document.createTreeWalker(ancestor, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        if (!range.intersectsNode(node)) return NodeFilter.FILTER_REJECT;
        if (node.nodeType === Node.ELEMENT_NODE && node.matches(".EOP,.Padding")) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    for (let node = ancestor; node; node = walker.nextNode()) {
      if (node.nodeType === Node.ELEMENT_NODE) {
        if ((node.matches(blocked) && !(page && node===root && node.matches("[aria-hidden=true],[contenteditable=false]"))) ||
            (node !== root && node.hasAttribute("contenteditable"))) return null;
        if (node.matches(".Paragraph,p")) block(node);
        if (node.matches("br")) {
          const p = node.closest(".Paragraph,p");
          if (!p || !root.contains(p)) return null;
          flushRun();
          block(p).append(document.createElement("br"));
        }
        continue;
      }
      const begin = node === range.startContainer ? range.startOffset : 0;
      const end = node === range.endContainer ? range.endOffset : node.length;
      const original = node.substringData(begin, end - begin);
      if (!original) continue;
      // Pretty-printed block markup may contain indentation between paragraphs.
      // It is layout whitespace, but real text outside a paragraph is unsupported.
      if (/^[ \t\r\n]+$/.test(original) && !node.parentElement.closest(".Paragraph,p") &&
          node.parentElement.matches("div,section,article") &&
          ["normal","nowrap"].includes(getComputedStyle(node.parentElement).whiteSpace)) continue;
      const el=node.parentElement;
      const spot=page ? {paragraph:root,run:el.closest(".TextRun") || root} : textSpot(root,node,true);
      const obstacle=el.closest(blocked);
      if (!spot?.run || (obstacle && (!page || (obstacle!==root && root.contains(obstacle))))) return null;
      const font = familyOf(spot.run, node);
      const source = font?.mode || "unknown";
      const destination = mode === "auto" ? source : mode;
      const keepFont = mode === "auto" || mode === "plain" || source === destination;
      const span = document.createElement("span");
      span.className = "keyjaya-passage-run";
      const style = getComputedStyle(node.parentElement);
      for (const key of characterStyles) span.style[key] = style[key];
      if (page) {
        // Selection paint is UI. Preserve the run's text colors on paste.
        const mark=el.closest(".Selected"), base=mark && getComputedStyle(mark.parentElement);
        if (base) {
          span.style.color=el.style.color || base.color;
          span.style.backgroundColor=el.style.backgroundColor || base.backgroundColor;
        }
      }
      span.style.fontFamily = keepFont ? style.fontFamily : destination === "unicode" ? "Aptos" : "ScaGoudy";
      // Blink merges the last paragraph into its neighbour during rich insertion.
      // Give it a style source independent of that neighbour while it computes
      // the final inline declarations (which Word can then save).
      for (const key of ["fontStyle", "fontFamily", "fontWeight"]) {
        span.style.setProperty("--keyjaya-" + key, span.style[key]);
      }
      span.style.whiteSpace = "pre-wrap";
      const paragraph = block(spot.paragraph);
      // A proofing boundary may divide a base letter from its combining mark.
      // Convert adjacent text of the same source encoding and style together.
      const left = begin ? node.data.slice(0,begin).at(-1) : adjacent(node,spot.paragraph,-1);
      const right = end < node.length ? node.data[end] : adjacent(node,spot.paragraph,1);
      if (pending && pending.span.parentNode === paragraph && pending.source === source &&
          pending.oldFamily === style.fontFamily && pending.span.style.cssText === span.style.cssText) {
        pending.text += original;
        pending.right = right;
      } else {
        flushRun();
        paragraph.append(span);
        pending = {span, text:original, source, destination, left, right, keepFont, oldFamily:style.fontFamily};
      }

    }
    flushRun();
    return {blocks,runs,locations:Array.from(blocks.keys(),paragraphLocation)};
  }

  function equivalent(before,after) {
    if (!after || before.blocks.size!==after.blocks.size || before.runs.length!==after.runs.length) return false;
    const current=after.blocks.values();
    let index=0;
    for (const fragment of before.blocks.values()) {
      if (!sameParagraph(before.locations[index],after.locations[index]) || !fragment.isEqualNode(current.next().value)) return false;
      index++;
    }
    return before.runs.every((run,i)=>{
      const other=after.runs[i];
      return run.left===other.left && run.right===other.right && run.source===other.source &&
        run.oldFamily===other.oldFamily;
    });
  }

  async function lookupWords(runs, mode, stillActive, autoItalics) {
    const groups = new Map();
    for (const run of runs) {
      run.matches = [];
      if (run.destination === "unknown") continue;
      const key = run.source + "/" + run.destination;
      if (!groups.has(key)) groups.set(key,new Map());
      run.words = groups.get(key);
      function include(match) {
        const token = match[0];
        if (token.length > 96 || token.includes("_") ||
            (match.index===0 && wordChar.test(run.left)) ||
            (match.index+token.length===run.text.length && wordChar.test(run.right))) return false;
        run.words.set(token,token);
        run.matches.push(match);
        return true;
      }
      for (const match of run.text.matchAll(passageTokens)) {
        if (include(match) || !/[‑–-]/.test(match[0])) continue;
        // A clipped or oversized compound may still contain whole words.
        for (const part of match[0].matchAll(wordParts)) {
          part.index+=match.index;
          include(part);
        }
      }
    }
    if (mode === "auto" && runs.length && !groups.size) return null;
    for (const [key, words] of groups) {
      const [source,destination] = key.split("/");
      const keys = [...words.keys()];
      for (let i=0;i<keys.length;i+=96) {
        if (!stillActive()) return false;
        const tokens = keys.slice(i,i+96);
        const reply = await chrome.runtime.sendMessage({type:"keyjaya-passage-words",source,destination,tokens,autoItalics});
        // A previously loaded worker can answer with plain strings during an
        // extension upgrade. Never interpret characters as [text, italic].
        if (!reply?.ok || !Array.isArray(reply.words) || reply.words.length!==tokens.length ||
            !reply.words.every(w=>autoItalics ? Array.isArray(w) && typeof w[0]==="string" &&
              typeof w[1]==="boolean" : typeof w==="string")) throw new Error("Dictionary unavailable");
        tokens.forEach((t,j)=>words.set(t,autoItalics ? reply.words[j] : [reply.words[j],false]));
        if (source==="unicode" && destination==="balaram") {
          // Unchanged accented text may be either already-encoded Sanskrit
          // or ordinary prose. Only the former needs a Legacy typeface.
          const unchanged=tokens.filter(t=>words.get(t)[0]===t && /[^\x00-\x7f]/.test(t));
          if (unchanged.length) {
            if (!stillActive()) return false;
            const decoded=await chrome.runtime.sendMessage({type:"keyjaya-passage-words",source,
              destination:"unicode",tokens:unchanged,autoItalics:false});
            if (!decoded?.ok || !Array.isArray(decoded.words) || decoded.words.length!==unchanged.length ||
                !decoded.words.every(w=>typeof w==="string")) throw new Error("Dictionary unavailable");
            unchanged.forEach((t,j)=>{if (decoded.words[j]===t) words.get(t)[2]=true;});
          }
        }
      }
    }
    return true;
  }
  function convertedHtml({runs,blocks}) {
    let changed=false;
    for (const run of runs) {
      const pieces=[];
      function append(text,italic=false,keepFamily=false) {
        if (!text) return;
        const last=pieces.at(-1);
        if (last && last.italic===italic && last.keepFamily===keepFamily) last.text+=text;
        else pieces.push({text,italic,keepFamily});
      }
      let start = 0;
      for (const match of run.matches) {
        const [text,italic,keepFamily]=run.words.get(match[0]);
        append(run.text.slice(start,match.index));
        append(text,italic && run.span.style.fontStyle==="normal",keepFamily);
        start = match.index + match[0].length;
      }
      append(run.text.slice(start));
      const result=pieces.map(piece=>piece.text).join("");
      const textChanged = result !== run.text;
      const alphabet = run.destination === "balaram" ? /[äéüåèÿýìïöòëçñùà]/iu : /[āīūṛṝḷḹṅñṭḍṇśṣḥṁṃ]/iu;
      const switchFont = !run.keepFont && (textChanged || pieces.some(piece=>
        !piece.keepFamily && alphabet.test(piece.text.normalize("NFC"))));
      if (!switchFont && !run.keepFont) {
        run.span.style.fontFamily = run.oldFamily;
        run.span.style.setProperty("--keyjaya-fontFamily",run.oldFamily);
      }
      const styleChanged=pieces.some(piece=>piece.italic);
      if (styleChanged || (switchFont && pieces.some(piece=>piece.keepFamily))) {
        const fragment=document.createDocumentFragment();
        for (const {text,italic,keepFamily} of pieces) {
          const span=run.span.cloneNode(false);
          if (keepFamily) {
            span.style.fontFamily=run.oldFamily;
            span.style.setProperty("--keyjaya-fontFamily",run.oldFamily);
          }
          if (italic) {
            span.style.fontStyle="italic";
            span.style.setProperty("--keyjaya-fontStyle","italic");
            // Include the semantic marker for Word's HTML paste importer.
            const emphasis=document.createElement("i");
            emphasis.textContent=text;
            span.append(emphasis);
          } else span.textContent=text;
          fragment.append(span);
        }
        run.span.replaceWith(fragment);
      } else run.span.textContent=result;
      changed ||= textChanged || switchFont || styleChanged;
    }
    if (!changed) return "";

    if (blocks.size === 1) return blocks.values().next().value.innerHTML;
    const output = document.createElement("div");
    for (const p of blocks.values()) {
      if (!p.hasChildNodes()) p.append(document.createElement("br"));
      output.append(p);
    }
    return output.innerHTML;
  }
  // Only this aggregate leaves the editor frame. The comparison strings and
  // DOM anchors live in the short-lived observer, never in the status report.
  let report=null, stopObservation=null;
  function beginReport(selected,source) {
    stopObservation?.();
    report={selected,source,changed:0,initial:null,matched:null,original:null,phase:"not-checked"};
    return report;
  }
  function visibleText(node) {
    const walker=document.createTreeWalker(node,NodeFilter.SHOW_TEXT|NodeFilter.SHOW_ELEMENT,{
      acceptNode(n) {
        if (n.nodeType===Node.TEXT_NODE) return NodeFilter.FILTER_ACCEPT;
        if (n.matches(".EOP,.Padding,[hidden],[inert],[aria-hidden=true]")) return NodeFilter.FILTER_REJECT;
        return n.matches("br") ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
      }
    });
    const parts=[];
    while (walker.nextNode()) parts.push(walker.currentNode.nodeType===Node.TEXT_NODE ? walker.currentNode.data : "\n");
    return parts.join("").replaceAll("\u00a0"," ");
  }
  function edgeLength(p,node,offset,before) {
    if (!p.contains(node)) return 0;
    const edge=document.createRange();
    edge.selectNodeContents(p);
    if (before) edge.setEnd(node,offset); else edge.setStart(node,offset);
    return visibleText(edge.cloneContents()).length;
  }
  function pageKey(p) {
    const id=p.getAttribute("paraid"), eid=p.getAttribute("paraeid");
    return id && eid ? JSON.stringify([id,eid]) : null;
  }
  function pageParagraphs(root,keys,scope=document) {
    const pages=new Map();
    if (!keys.size) return pages;
    for (const p of scope.querySelectorAll(pageParagraph)) {
      const key=pageKey(p);
      if (!keys.has(key) || root.contains(p) || !renderedPage(p)) continue;
      // A split paragraph may have several page fragments with the same ID.
      pages.set(key,pages.has(key) ? null : p);
    }
    return pages;
  }
  function wordPage(root,locations) {
    const keys=new Set(locations.map(({node})=>pageKey(node)).filter(Boolean));
    if (!keys.size) return null;
    let owner=wordSurfaces(root)?.owner || root.ownerDocument;
    let pages=pageParagraphs(root,keys,owner);
    // Some layouts place the editing panel and the page in sibling containers.
    if (!pages.size && owner!==root.ownerDocument) {
      owner=root.ownerDocument;
      pages=pageParagraphs(root,keys,owner);
    }
    return pages.size ? {owner,pages} : null;
  }
  function includePageBlanks(root,owner,entries) {
    // Word's typing surface may omit empty paragraphs that the saved page
    // displays between two selected paragraphs. Only fill a gap between
    // those exact adjacent anchors, without searching the document by text.
    const pages=[...owner.querySelectorAll(pageParagraph)].filter(p=>!root.contains(p) && renderedPage(p));
    const positions=new Map(pages.map((p,i)=>[p,i]));
    const keys=new Set(entries.map(e=>e.page).filter(Boolean));
    const expanded=[];
    for (const entry of entries) {
      const left=positions.get(expanded.at(-1)?.pageNode), right=positions.get(entry.pageNode);
      if (left!==undefined && right!==undefined) {
        if (right<=left) return null;
        for (let i=left+1;i<right;i++) {
          const p=pages[i],key=pageKey(p),body=visibleText(p);
          if (keys.has(key) || (body!=="" && body!=="\n") || unsupportedFragment(p)) return null;
          keys.add(key);
          expanded.push({p,page:key,pageNode:p,out:document.createElement("p"),source:"",left:0,right:0});
        }
      }
      expanded.push(entry);
    }
    return expanded;
  }
  function rangeContext(root,range,blocks,locations,initialPage=null) {
    const entries=Array.from(blocks.values(),(out,i)=>{
      const p=locations[i].node;
      const source=out.innerHTML==="<br>" && visibleText(p)==="\n" ? "" : visibleText(out);
      return {p,out,source,left:edgeLength(p,range.startContainer,range.startOffset,true),
        right:edgeLength(p,range.endContainer,range.endOffset,false)};
    });
    // Word can expose a real browser selection in a transient editing layer.
    // A separate page with the same paragraph IDs is backed by Word's model.
    // Keep using that model if Word unmounts the page during dictionary lookup.
    const view=wordPage(root,locations) || initialPage;
    if (view) {
      for (const e of entries) {
        const key=pageKey(e.p), page=view.pages.get(key);
        if (!page) continue;
        if (visibleText(page)!==visibleText(e.p)) return {stale:true};
        e.page=key;
        e.pageNode=page;
      }
      const complete=includePageBlanks(root,view.owner,entries);
      return complete ? {owner:view.owner,entries:complete,pageOnly:true} : {stale:true};
    }
    const all=visibleParagraphs(root);
    const first=all.indexOf(entries[0]?.p);
    if (first<0 || !entries.every((e,i)=>all[first+i]===e.p)) return null;
    return {entries,previous:all[first-1],next:all[first+entries.length]};
  }
  function convertedParagraph(entry) {
    if (!entry.left && !entry.right && entry.out.innerHTML==="<br>" &&
        (entry.source==="" || visibleText(entry.p)==="\n")) return "";
    return visibleText(entry.out);
  }
  function observeResult(root,check,current) {
    if (!check || report!==current) return;
    const {entries,previous,next}=check;
    const changed=entries.map((e,index)=>({
      index, key:pageKey(e.p), page:e.page, source:e.source,
      expected:convertedParagraph(e), left:e.left, right:e.right
    }))
      .filter(e=>e.source!==e.expected);
    current.changed=changed.length;
    if (!changed.length) {current.phase="no-text-changes";return;}
    const host=root.parentNode, editorId=root.id, count=entries.length;
    function editor() {
      if (root.isConnected) return root;
      const replacement=editorId && document.getElementById(editorId);
      return replacement?.isContentEditable && replacement.parentNode===host ? replacement : null;
    }
    let watched=new Set(), redrawn=false, timer, finishTimer;
    const pageKeys=new Set(changed.map(e=>e.page).filter(Boolean));
    function selectedText(p,e) {
      const text=visibleText(p);
      return text.slice(e.left,text.length-e.right);
    }
    function checkPageView() {
      const verified=changed.filter(e=>e.page);
      if (!verified.length) return;
      const pages=pageParagraphs(editor()||root,new Set(verified.map(e=>e.page)),check.owner || document);
      current.pageCount=verified.length;
      current.pageMatched=verified.every(e=>pages.get(e.page)) ?
        verified.filter(e=>selectedText(pages.get(e.page),e)===e.expected).length : null;
    }

    function sample() {
      if (check.pageOnly) {
        const pages=pageParagraphs(root,pageKeys,check.owner);
        const found=changed.map(e=>pages.get(e.page));
        watched=new Set(found.filter(Boolean));
        if (found.some(p=>!p)) {current.matched=current.original=null;return;}
        current.matched=changed.filter((e,i)=>selectedText(found[i],e)===e.expected).length;
        current.original=changed.filter((e,i)=>selectedText(found[i],e)===e.source).length;
        return;
      }
      const surface=editor(), all=surface ? visibleParagraphs(surface) : [];
      // Use the original neighbours (or the ends of the editor). Never search
      // the document for matching prose, which could occur more than once.
      const lo=previous ? all.indexOf(previous)+1 : 0, hi=next ? all.indexOf(next) : all.length;
      if (!surface || (previous && lo===0) || hi-lo!==count) {
        current.matched=current.original=null;
        return;
      }
      watched=new Set(all.slice(lo,hi));
      let matched=0, original=0;
      for (const e of changed) {
        const p=all[lo+e.index], key=pageKey(p);
        if (e.key && key && e.key!==key) {current.matched=current.original=null;return;}
        const selected=selectedText(p,e);
        if (selected===e.expected) matched++;
        else if (selected===e.source) original++;
      }
      current.matched=matched;current.original=original;
    }
    sample();
    current.initial=current.matched;
    current.phase="watching";
    function withinWatched(node) {
      for (let n=node;n && n!==host;n=n.parentNode) if (watched.has(n)) return true;
      return false;
    }
    function touches(records) {
      const removed=r=>Array.from(r.removedNodes).some(n=>
        n===root || (n.nodeType===Node.ELEMENT_NODE && [...watched].some(p=>n.contains(p))));
      if (records.some(r=>withinWatched(r.target) || removed(r))) return true;
      // A virtualized page may have no paragraphs to watch immediately after
      // paste. Detect those same paragraph IDs when Word mounts them again.
      if (check.pageOnly && current.matched===null && records.some(r=>r.addedNodes.length)) {
        const pages=pageParagraphs(root,pageKeys,check.owner);
        return [...pages.values()].some(p=>p && !watched.has(p));
      }
      return false;
    }
    const observer=new MutationObserver(records=>{
      if (!touches(records)) return;
      redrawn=true;
      clearTimeout(timer);timer=setTimeout(sample,80);
    });
    observer.observe(check.pageOnly ? check.owner : root,{subtree:true,childList:true,characterData:true});
    if (!check.pageOnly && host) observer.observe(host,{childList:true});
    const interrupted=e=>{if (e.isTrusted && editor()?.contains(e.target)) stop();};
    function stop(final=false) {
      if (final) {
        redrawn ||= touches(observer.takeRecords());
        sample();
        checkPageView();
      }
      current.phase=final ? (redrawn ? "redrawn" : "no-redraw") : "interrupted";
      observer.disconnect();
      document.removeEventListener("beforeinput",interrupted,true);
      document.removeEventListener("input",interrupted,true);
      clearTimeout(timer);clearTimeout(finishTimer);
      stopObservation=null;
    }
    stopObservation=stop;
    document.addEventListener("beforeinput",interrupted,true);
    document.addEventListener("input",interrupted,true);
    finishTimer=setTimeout(()=>stop(true),3000);
  }
  function projectedPlan(target,mode,textSpot,familyOf,adjacent) {
    const blocks=new Map(), runs=[], locations=[];
    for (const {p,r} of target.parts) {
      const item=readPassage(p,r,mode,textSpot,familyOf,adjacent,true);
      if (!item || item.blocks.size!==1 || !item.blocks.has(p)) return null;
      blocks.set(p,item.blocks.get(p));
      runs.push(...item.runs);locations.push(...item.locations);
    }
    return {blocks,runs,locations};
  }
  function copyProof(target) {
    // Word can export its complete logical range to an event DataTransfer or
    // select it in its own offscreen ClipboardElement. Neither operation reads
    // the system clipboard. Only a confirmed shortcut reaches this path.
    const {root,parts,owner}=target;
    const {clipboard}=wordSurfaces(root);
    const expected=parts.map(p=>p.text).join("\n");
    const normalized=text=>text.replace(/\r\n?/g,"\n").replaceAll("\u00a0"," ");
    function compare(text) {
      text=normalized(text);
      if (text===expected) return {trailing:false};
      return text===expected+"\n" ? {trailing:true} : null;
    }
    function mirror(reportedText) {
      const sel=document.getSelection();
      if (!clipboard || !sel?.rangeCount || sel.isCollapsed ||
          !clipboard.contains(sel.anchorNode) || !clipboard.contains(sel.focusNode)) return undefined;
      const selected=clipboardProjection(root,owner,clipboard,sel.getRangeAt(0));
      if (!selected.complete) return null;
      const body=selected.parts.map(p=>p.text).join("\n");
      if (reportedText!==undefined && normalized(reportedText)!==body && normalized(reportedText)!==body+"\n") return null;
      const proof=compare(body);
      if (proof) return proof;
      // The page may be virtualized. Upgrade to the complete native range
      // only if it contains the same identified visible paragraphs in order.
      let i=0;
      for (const p of selected.parts) {
        const seen=parts[i];
        if (seen && typeof seen.key==="string" && p.key===seen.key && p.text===seen.text) i++;
      }
      return i===parts.length && selected.count>parts.length ? {exported:selected} : null;
    }
    if (target.source==="clipboard") return {trailing:false};
    const proof=mirror();
    if (proof!==undefined) return proof;
    // Even two painted endpoints can have an unmounted page between them.
    // Verify the full text before asking Word to replace its model selection.
    const changes=new MutationObserver(()=>{});
    preparingCopy={root,clipboard};
    if (clipboard) changes.observe(clipboard,{subtree:true,childList:true,characterData:true});
    try {
      for (const surface of [clipboard,root]) {
        if (!surface) continue;
        const data=new DataTransfer();
        surface.dispatchEvent(new ClipboardEvent("copy",{bubbles:true,cancelable:true,clipboardData:data}));
        const plain=data.types.includes("text/plain") ? data.getData("text/plain") : undefined;
        if (plain!==undefined) return compare(plain) || mirror(plain) || null;
        const after=mirror();
        if (after!==undefined) return after;
        if (clipboard && changes.takeRecords().length) {
          const ps=[...clipboard.querySelectorAll(".Paragraph,p")];
          if (ps.length) return compare(ps.map(visibleText).join("\n"));
        }
      }
    } finally {changes.disconnect();preparingCopy=null;}
    return null;
  }
  async function convertProjection(target,mode,textSpot,familyOf,adjacent,current,autoItalics) {
    const {root}=target, ticket=generation;
    const active=()=>ticket===generation && document.hasFocus() && (root.contains(document.activeElement) || clipboardOwner(document.activeElement)===root);
    const read=projection=>projectedPlan(projection,mode,textSpot,familyOf,adjacent);
    let now=wordProjection(root,target.source==="page");
    if (!target.complete) return "Unsupported passage selection";
    if (!sameProjection(target,now)) return "Selected passage changed";
    const plan=read(now);
    if (!plan) return "Unsupported passage selection";
    try {
      const ready=await lookupWords(plan.runs,mode,active,autoItalics);
      if (!active()) return "Selection moved";
      if (ready===null) return "No unambiguous document font";
    } catch {return "Passage dictionary unavailable";}
    now=wordProjection(root,target.source==="page");
    if (!sameProjection(target,now) || !equivalent(plan,read(now))) return "Selected passage changed";
    if (now.source==="editor") {
      const first=now.parts[0].r,last=now.parts.at(-1).r;
      const range=document.createRange();
      range.setStart(first.startContainer,first.startOffset);range.setEnd(last.endContainer,last.endOffset);
      const end=now.parts.at(-1);
      // Blink would split out an extra empty paragraph at each end if the
      // final noneditable Word paragraph marker were left just after the range.
      if (now.count>1 && !end.right && end.p.lastElementChild?.matches(".EOP,.Padding"))
        range.setEnd(end.p,end.p.childNodes.length);
      const fragment=range.cloneContents();
      if (unsupportedFragment(fragment)) return "Unsupported passage selection";
      const check=rangeContext(root,range,plan.blocks,now.parts.map(({p})=>paragraphLocation(p)));
      const html=convertedHtml(plan);
      if (!html) {current.phase="no-text-changes";return "Selection already matches";}
      const sel=document.getSelection();
      sel.setBaseAndExtent(range.startContainer,range.startOffset,range.endContainer,range.endOffset);
      if (!root.contains(sel.anchorNode) || !root.contains(sel.focusNode) || sel.isCollapsed ||
          sel.getRangeAt(0).compareBoundaryPoints(Range.START_TO_START,range)!==0 ||
          sel.getRangeAt(0).compareBoundaryPoints(Range.END_TO_END,range)!==0) return "Selection moved";
      return commitRange(root,sel,html,check,current);
    }
    const output=[...plan.blocks.values()];
    const entries=now.parts.map(({p,text,left,right},i)=>({p,out:output[i],page:pageKey(p),source:text,left,right}));
    const html=convertedHtml(plan);
    if (!html) {current.phase="no-text-changes";return "Selection already matches";}
    const proof=copyProof(now);
    if (!proof) return "Word did not confirm the highlighted range";
    if (proof.exported) {
      if (!active() || !sameProjection(now,wordProjection(root,true))) return "Selected passage changed";
      current.selected=proof.exported.count;current.source="clipboard";
      return convertProjection(proof.exported,mode,textSpot,familyOf,adjacent,current,autoItalics);
    }
    // Copy preparation may move Word's native selection into the clipboard
    // view. Do not focus anything, set a DOM selection or insert at the caret.
    const {clipboard}=wordSurfaces(root);
    const receiver=document.activeElement;
    if (ticket!==generation || !document.hasFocus() || !(receiver===root || receiver===clipboard) ||
        !sameProjection(now,wordProjection(root,now.source==="page"))) return "Selected passage changed";
    return pasteIntoWord(root,receiver,html,{entries,owner:target.owner,pageOnly:true},current,proof.trailing);
  }
  function wordClipboardHtml(entries,html,trailing) {
    if (entries.length===1 && !trailing) return html;
    const fragment=document.createElement("div");
    for (const entry of entries) {
      const out=entry.out.cloneNode(true);
      const source=entry.pageNode || entry.p;
      const wrapper=source.parentElement?.closest(".ParaWrappingDiv");
      const marker=source.querySelector(".EOP") || entry.p.querySelector(".EOP");
      // Word lays out line and paragraph spacing on several different
      // elements. A computed zero margin in its editing surface must not
      // override the document's paragraph style when Word imports the HTML.
      for (const prop of ["marginTop","marginBottom","paddingTop","paddingBottom","lineHeight","textIndent"]) {
        const inside=source.style[prop], outside=wrapper?.style[prop];
        const explicit=(inside && inside!=="0px" ? inside : outside) || inside || entry.p.style[prop];
        out.style[prop]=explicit || "";
        if (!explicit && wrapper && /^(margin|padding)/.test(prop)) {
          const spacing=getComputedStyle(wrapper)[prop];
          if (parseFloat(spacing)) out.style[prop]=spacing;
        }
      }
      for (const name of ["data-ccp-props","data-ccp-parastyle"]) {
        const value=source.getAttribute(name) ?? marker?.getAttribute(name) ?? entry.p.getAttribute(name);
        if (value!==null) out.setAttribute(name,value);
      }
      out.className="Paragraph";
      const empty=convertedParagraph(entry)==="";
      if (empty || marker?.hasAttribute("data-ccp-props")) {
        // Word exports a paragraph mark with its own formatting. Bare
        // <p><br></p> can disappear when the Word model imports rich text.
        const eop=document.createElement("span");
        eop.className="EOP";
        eop.setAttribute("data-ccp-props",out.getAttribute("data-ccp-props") || "{}");
        if (marker) {
          for (const prop of ["fontFamily","fontSize","fontWeight","fontStyle"])
            eop.style[prop]=marker.style[prop];
        }
        if (empty) {out.replaceChildren();eop.textContent="\u00a0";}
        out.append(eop);
      }
      fragment.append(out);
    }
    // In Word's HTML importer a final block already terminates a paragraph.
    // The last selected run merges with the destination paragraph unless the
    // selection actually includes its separator. Keep the paragraph's markup.
    if (!trailing) fragment.lastElementChild.style.display="inline";
    return fragment.innerHTML;
  }
  function wordPasteUndo(root,check) {
    const pages=()=>[...check.owner.querySelectorAll(pageParagraph)].filter(p=>!root.contains(p) && renderedPage(p));
    const before=pages(), entries=check.entries;
    const first=before.indexOf(entries[0].pageNode || entries[0].p);
    if (first<0 || !entries.every((e,i)=>before[first+i]===(e.pageNode || e.p))) return null;
    const clean=text=>text.replace(/[\u200b\ufeff]/g,"").replace(/^\n$/,"");
    const body=p=>clean(visibleText(p));
    const expected=entries.map((entry,i)=>{
      const text=visibleText(before[first+i]);
      return clean(text.slice(0,entry.left)+convertedParagraph(entry)+text.slice(text.length-entry.right));
    });
    const lastChange=expected.findLastIndex((value,i)=>value!==body(before[first+i]));
    if (lastChange<0) return null;
    const wholePage=first===0 && entries.length===before.length;
    const endsBlank=expected.at(-1)==="";
    return {root,matches:()=>{
      const now=pages();
      if (expected.every((value,i)=>now[first+i] && body(now[first+i])===value)) return true;

      const sel=document.getSelection();
      if (!sel?.isCollapsed || !root.contains(sel.focusNode)) return false;
      const node=sel.focusNode;
      const caret=(node.nodeType===Node.ELEMENT_NODE ? node : node.parentElement)?.closest(".Paragraph,p");
      if (!caret || !root.contains(caret)) return false;
      // For a whole-page paste, Word sometimes paints every paragraph except
      // the final blank. Verify the prefix on the page and the blank at the caret.
      if (wholePage && endsBlank && now.length===expected.length-1 && body(caret)==="" &&
          now.every((p,i)=>body(p)===expected[i])) return true;

      // A redraw can also replace the entire page. Require the changed text
      // at the endpoint, skipping only blanks included in this conversion.
      if (expected.slice(lastChange+1).some(Boolean)) return false;
      const editor=visibleParagraphs(root);
      const at=editor.indexOf(caret);
      for (let n=0; n<expected.length-lastChange && at>=n; n++) {
        const text=body(editor[at-n]);
        if (text) return text===expected[lastChange];
      }
      return false;
    }};
  }
  function pasteIntoWord(root,receiver,html,check,current,trailing=false) {
    const data=new DataTransfer();
    current.selected=check.entries.length;
    const plain=check.entries.map(convertedParagraph).join("\n");
    data.setData("text/html",wordClipboardHtml(check.entries,html,trailing));
    data.setData("text/plain",trailing ? plain+"\n" : plain);
    const paste=new ClipboardEvent("paste",{bubbles:true,cancelable:true,clipboardData:data});
    const candidate=wordPasteUndo(root,check);
    receiver.dispatchEvent(paste);
    current.undoState=!candidate ? "missing-anchor" : !paste.defaultPrevented ? "paste-unacknowledged" : "armed";
    if (paste.defaultPrevented) modelEdit=candidate;
    try {observeResult(root,check,current);}
    catch {current.phase="unavailable";}
    return paste.defaultPrevented || (current.changed>0 && current.initial===current.changed) ?
      "Sent passage to Word" : "Word declined the edit";
  }
  async function convert(target, mode, textSpot, familyOf, adjacent, current, autoItalics) {
    clear();
    if (target.projected) return convertProjection(target,mode,textSpot,familyOf,adjacent,current,autoItalics);
    if (!matches(target)) return "Selection moved";
    const {root} = target, sel = document.getSelection(), ticket = generation;
    const read = ()=>readPassage(root,sel.getRangeAt(0),mode,textSpot,familyOf,adjacent);
    const plan=read();
    if (!plan) return "Unsupported passage selection";
    const initialPage=wordPage(root,plan.locations);
    const stillActive=()=>ticket===generation && document.hasFocus();
    let dirty=false, locations=plan.locations;
    const observer=new MutationObserver(()=>{dirty=true;});
    observer.observe(root,{subtree:true,childList:true,characterData:true,attributes:true});
    try {
      const ready=await lookupWords(plan.runs,mode,stillActive,autoItalics);
      if (!stillActive() || !matches(target)) return "Selection moved";
      if (ready===null) return "No unambiguous document font";
      // Word can rewrap runs, redraw proofing or repaint other paragraphs while
      // the local dictionary works. Compare the actual input to this edit.
      if (dirty || observer.takeRecords().length) {
        const fresh=read();
        if (!equivalent(plan,fresh)) return "Selected passage changed";
        locations=fresh.locations;
      }
    } catch {
      return "Passage dictionary unavailable";
    } finally { observer.disconnect(); }
    const check=rangeContext(root,sel.getRangeAt(0),plan.blocks,locations,initialPage);
    const html=convertedHtml(plan);
    if (!html) {current.phase="no-text-changes";return "Selection already matches";}
    return commitRange(root,sel,html,check,current);
  }
  function commitRange(root,sel,html,check,current) {
    if (check?.stale) return "Selected passage changed";
    if (check?.pageOnly) {
      if (!document.hasFocus() || !root.contains(document.activeElement) || sel.isCollapsed ||
          !root.contains(sel.anchorNode) || !root.contains(sel.focusNode)) return "Selection moved";
      return pasteIntoWord(root,root,html,check,current);
    }
    if (!document.execCommand("insertHTML", false, html)) return "Word declined the edit";
    // Backspace may use this history item only at the untouched end of our
    // own transaction. Word's regular Ctrl+Z remains available after redraws.
    if (sel.isCollapsed && root.contains(sel.focusNode)) {
      const observer = new MutationObserver(records=>{
        // Layout bookkeeping on the editor does not create a native undo item.
        if (records.some(r=>r.type!=="attributes" || r.target!==root ||
            !r.attributeName.startsWith("data-"))) clear();
      });
      observer.observe(root, {subtree:true, childList:true, characterData:true, attributes:true});
      lastEdit = {root, node:sel.focusNode, offset:sel.focusOffset, observer};
    }
    try {
      if (check) observeResult(root,check,current);
      else current.phase="unavailable";
    } catch { current.phase="unavailable"; }
    return "Passage converted";
  }
  function ownsCaret(root) {
    const sel = document.getSelection();
    return lastEdit?.root === root && sel.isCollapsed && lastEdit.node === sel.focusNode &&
      lastEdit.offset === sel.focusOffset;
  }
  function undo(root,nativeUndo) {
    if (modelEdit) {
      const edit=modelEdit;
      const ready=edit.root===root && edit.matches();
      if (report) report.undoState=ready ? "native-undo" : "different-passage";
      if (ready) {
        const ticket=generation;
        modelEdit=null;
        stopObservation?.();
        nativeUndo(()=>ticket===generation && edit.matches());
        return true;
      }
    }
    if (!ownsCaret(root)) return false;
    stopObservation?.();
    clear();
    return document.execCommand("undo", false);
  }
  document.addEventListener("selectionchange", () => {
    if (lastEdit && !ownsCaret(lastEdit.root)) clear();
  });
  document.addEventListener("beforeinput",()=>{if (modelEdit) clear("intervening-input");},true);
  return {modelRoot:()=>modelEdit?.root, selection, shortcutSelection, scriptureBounds, scriptureHighlight, clipboardOwner, projectedFontNode,
    preparingWordFocus, firstText, convert, undo, clear, beginReport, status:()=>report};
})();
