// Read a small, inert subset of copied Word HTML. Never put clipboard HTML in
// a DOM or use it as output. Unrecognized or ambiguous formatting is refused.
(function(root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory(require("./encoding.js"));
  else root.KeyJayaClipboard = factory(root.KeyJayaEncoding);
})(globalThis, function(enc) {
  "use strict";
  const fail = message => { throw new Error(message); };
  const bad = () => fail("The copied formatting could not be verified. Select one Word word or letter.");
  const named = {amp:"&",quot:'"',apos:"'",lt:"<",gt:">",nbsp:"\xa0",shy:"\u00ad",ensp:"\u2002",emsp:"\u2003",thinsp:"\u2009",rsquo:"’",lsquo:"‘",ldquo:"“",rdquo:"”"};
  for (const [names, first] of [
    ["Agrave Aacute Acirc Atilde Auml Aring AElig Ccedil Egrave Eacute Ecirc Euml Igrave Iacute Icirc Iuml ETH Ntilde Ograve Oacute Ocirc Otilde Ouml times Oslash Ugrave Uacute Ucirc Uuml Yacute THORN szlig", 192],
    ["agrave aacute acirc atilde auml aring aelig ccedil egrave eacute ecirc euml igrave iacute icirc iuml eth ntilde ograve oacute ocirc otilde ouml divide oslash ugrave uacute ucirc uuml yacute thorn yuml", 224]]) {
    names.split(" ").forEach((n,i) => named[n]=String.fromCharCode(first+i));
  }
  function entities(s) {
    return s.replace(/&(#x[\da-f]+|#\d+|[\da-z]+);/gi, (_,s) => {
      if (s[0] !== "#") return Object.hasOwn(named,s) ? named[s] : bad();
      const n = s[1].toLowerCase() === "x" ? parseInt(s.slice(2),16) : Number(s.slice(1));
      return n && n <= 0x10ffff && !(n>=0xd800 && n<=0xdfff) ? String.fromCodePoint(n) : bad();
    });
  }
  const hasClass = (node, pattern) => (node.a.class || "").split(/\s+/).some(c => pattern.test(c));
  const familyKey = s => s.trim().replace(/^@+/, "").replace(/\s+/gu, " ").toLowerCase();
  const voids = new Set("area base br col embed hr img input link meta param source track wbr".split(" "));
  const active = new Set("script a button input textarea select option template noscript picture img svg canvas math object embed iframe frame video audio form table hr".split(" "));
  const runs = new Set("span p font b strong i em u s strike sub sup".split(" "));
  // Parse complete tag tokens and attribute quoting, without browser recovery
  // for malformed fragments which might otherwise change the inferred font.
  function readTag(raw) {
    const m = /^<([a-z][\w:.-]*)/i.exec(raw);
    if (!m) bad();
    let p = m[0].length, count=0;
    const a = Object.create(null);
    while (p<raw.length) {
      const rest=raw.slice(p);
      if (/^\s*\/?>$/.test(rest)) return {tag:m[1].toLowerCase(),a};
      const attr=/^\s+([^\s=\/'"><]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>"'`=<>]+)))?/.exec(rest);
      if (!attr || ++count>160) bad();
      const n=attr[1].toLowerCase();
      if (Object.hasOwn(a,n) || /^on[a-z]/.test(n) || n==="contenteditable" && (attr[2]??attr[3]??attr[4])==="true") bad();
      a[n]=entities(attr[2]??attr[3]??attr[4]??""); p+=attr[0].length;
    }
    bad();
  }
  function scan(html) {
    // Chromium on Linux supplies HTML; some platform bridges retain the
    // standard CF_HTML header. Its fragment comments still delimit the text.
    if (/^Version:[0-9.]+\r?\n/i.test(html)) {
      const i=html.indexOf("<"); if (i<0 || !/^Version:[^<]*StartHTML:\s*[\d-]+[^<]*EndHTML:\s*[\d-]+[^<]*$/i.test(html.slice(0,i))) bad();
      html=html.slice(i);
    }
    const styles=[], text=[], stack=[];
    let part=0, markers=false,nodes=0, desktopWord=false;
    const tok=/<!--[\s\S]*?-->|<!doctype\s+[^<>]*>|<\/?[A-Za-z](?:[^<>"']|"[^"]*"|'[^']*')*>|[^<]+/giy;
    for(let i=0; i<html.length;) {
      tok.lastIndex=i; const m=tok.exec(html); if(!m || ++nodes>9000) bad();
      i=tok.lastIndex; const raw=m[0];
      if(raw.startsWith("<!--")) {
        if (/^<!--\s*StartFragment\s*-->$/i.test(raw)) {if(part!==0) bad(); part=1;markers=true;}
        if (/^<!--\s*EndFragment\s*-->$/i.test(raw)) {if(part!==1) bad();part=2;}
        continue;
      }
      if (/^<!doctype/i.test(raw)) continue;
      if (raw.startsWith("</")) {
        const close=/^<\/([\w:.-]+)\s*>$/i.exec(raw)?.[1]?.toLowerCase();
        if(!close || stack.pop()?.tag!==close) bad();
        continue;
      }
      if(raw[0]!== "<") {
        if(!stack.some(n=>n.tag==="head" || n.tag==="title")) text.push({v:entities(raw), stack:[...stack], part});
        continue;
      }
      const node=readTag(raw), tag=node.tag;
      if ((tag==="html" && node.a["xmlns:w"]==="urn:schemas-microsoft-com:office:word") ||
          (tag==="meta" && /^generator$/i.test(node.a.name||"") && /^Microsoft Word(?:[\s\d.]|$)/i.test(node.a.content||""))) desktopWord=true;
      if(tag==="style") {
        const end=/<\/style\s*>/ig; end.lastIndex=i; const e=end.exec(html); if(!e) bad();
        styles.push(html.slice(i,e.index)); i=end.lastIndex; continue;
      }
      if(active.has(tag) || (tag==="link" && /stylesheet/i.test(node.a.rel||""))) bad();
      if(tag==="br") text.push({v:"\n",stack:[...stack],part});
      if(!voids.has(tag) && !raw.endsWith("/>")) {stack.push(node);if(stack.length>64) bad();}
    }
    if(stack.length || (markers && part!==2)) bad();
    return {styles, desktopWord, pieces:text.filter(t=>!markers || t.part===1)};
  }
  // Accept local type/class/id selectors and descendant selectors. Decline a
  // document with unsupported font-affecting selectors instead of guessing.
  function selector(s) {
    const parts=s.trim().split(/\s+/), terms=[]; let priority=0;
    for(const part of parts) {
      if(!/^(?:\*|[\w-]+)?(?:[.#][\w-]+)*$/.test(part)||!part) bad();
      const tag=/^[\w-]+/.exec(part)?.[0]?.toLowerCase();
      const attrs=[...part.matchAll(/([.#])([\w-]+)/g)];
      priority+=(tag?1:0)+attrs.reduce((s,m)=>s+(m[1]==="#"?10000:100),0);
      terms.push(n=>(!tag || n.tag===tag) && attrs.every(m=>m[1]==="#" ? n.a.id===m[2] : (n.a.class||"").split(/\s+/).includes(m[2])));
    }
    return {priority, explicit:/[.#]/.test(parts.at(-1)), test(stack,k) {
      if(!terms.at(-1)(stack[k])) return false;
      for(let n=terms.length-2; n>=0; n--) {
        do { if(--k<0) return false; } while(!terms[n](stack[k]));
      }
      return true;
    }};
  }
  function declarations(s) {
    const out=[];
    // MS font families contain no parentheses or semicolons. Do not attempt
    // to interpret CSS escapes, imports, or overridden font variables.
    for(const d of s.split(";")) {
      const m=/^\s*([\w-]+)\s*:\s*([\s\S]*?)\s*$/.exec(d); if(!m) continue;
      const prop=m[1].toLowerCase(); if(!["font-family","font","mso-ascii-font-family","mso-hansi-font-family","display","visibility","mso-hide","all"].includes(prop)) continue;
      let val=m[2].trim(); const important=/\s*!important\s*$/i.test(val);
      val=val.replace(/\s*!important\s*$/i,"");
      if(prop==="display" || prop==="visibility" || prop==="mso-hide") {
        if(/^(?:none|hidden|collapse|all)$/i.test(val)) out.push({prop:"hidden",val:"1",important}); continue;
      }
      if(prop==="font" && !/^(inherit|unset|initial|revert)$/i.test(val)) {
        const size=/(?:^|\s)(?:[\d.]+(?:px|pt|em|rem|%|pc|mm|cm|in)|xx?-small|small|medium|large|x-large)(?:\s*\/\s*[^\s]+)?\s+(.+)$/i.exec(val);
        val=size ? size[1] : "?";
      }
      out.push({prop:prop.startsWith("mso-")?prop:"font-family",val,important});
    }
    return out;
  }
  function rules(styles) {
    const output=[];
    for(let sheet of styles) {
      sheet=sheet.replace(/\/\*[\s\S]*?\*\//g,"").replace(/<!--|-->/g,"").trim();
      if(/@import\b|\\/.test(sheet)) bad();
      // Ignore definitions with no selector that could style a selected run.
      sheet=sheet.replace(/@(?:font-face|page|list)\b[^{}]*\{[^{}]*\}/gi,"");
      const rule=/\s*([^{}]+)\{([^{}]*)\}\s*/gy;
      for(let i=0;i<sheet.length;) {
        if(!sheet.slice(i).trim()) break;
        rule.lastIndex=i;const m=rule.exec(sheet);if(!m) bad();i=rule.lastIndex;
        const ds=declarations(m[2]);
        if(ds.length) for(const s of m[1].split(",")) {
          output.push({selector:selector(s),ds}); if(output.length>256) bad();
        }
      }
    }
    return output;
  }
  function family(val) {
    if(/^(inherit|unset)$/i.test(val)) return undefined;
    const first=val.split(",")[0].trim().replace(/^(['"])(.*)\1$/,"$2").trim();
    if(!/^[\p{L}\p{N} @_.-]{1,100}$/u.test(first) || /^(?:initial|revert(?:-layer)?|auto|serif|sans-serif|monospace|system-ui|fantasy|cursive|emoji|math|ui-.+)$/i.test(first)) return null;
    return first;
  }
  function runFont(stack, css) {
    let current=null;
    for(let k=0;k<stack.length;k++) {
      const n=stack[k], props=new Map();
      const apply=(d,p,evidence) => {
        const score=p+(d.important?1e9:0);
        if(!props.has(d.prop) || props.get(d.prop).score<=score) props.set(d.prop,{score,val:d.val,evidence});
      };
      const genuine=runs.has(n.tag) || (n.tag==="div" && hasClass(n,/^(?:MsoNormal|Paragraph)$/i));
      for(const r of css) if(r.selector.test(stack,k))
        for(const d of r.ds) apply(d,r.selector.priority,genuine && r.selector.explicit);
      if(n.tag==="font" && n.a.face) apply({prop:"font-family",val:n.a.face},-1,true);
      if(n.a.style) {
        if(/\\|\/\*/.test(n.a.style)) bad();
        for(const d of declarations(n.a.style)) apply(d,100000000,genuine);
      }
      if(props.has("hidden") || Object.hasOwn(n.a,"hidden") || n.a["aria-hidden"]==="true") bad();
      const selected=[];
      for(const prop of ["font-family","mso-ascii-font-family","mso-hansi-font-family"]) {
        const m=props.get(prop); if(!m) continue;
        const face=family(m.val);
        if(face===undefined) continue;
        selected.push(m.evidence ? face : null);
      }
      if(selected.length) {
        if(selected.some(f=>!f)) current=null;
        else {if(!selected.every(f=>familyKey(f)===familyKey(selected[0]))) bad();current=selected[0];}
      }
    }
    return current;
  }
  function inspect({html,plain}={}) {
    if(typeof html!=="string" || typeof plain!=="string" || html.length>524288 || plain.length>128 || !html || !plain) bad();
    const selection=/^([ \t\u00a0]*)([\p{L}\p{M}\d]+(?:-[\p{L}\p{M}\d]+)*)([ \t\u00a0]*)$/u.exec(plain);
    if(!selection || selection[2].length>96) fail("Select a single word or letter in Word.");
    const parsed=scan(html), css=rules(parsed.styles), chunks=parsed.pieces;
    let text="",font=null,source=null,block=undefined; const boundaryFonts=[];
    for(const {v,stack} of chunks) {
      // Formatting-only indentation between copied HTML elements is not part
      // of Word's text. Spaces and explicit end-of-paragraph runs are retained.
      if(/^\s*$/.test(v) && /[\r\n]/.test(v) && !stack.some(n=>runs.has(n.tag))) continue;
      const eop=stack.some(n=>n.tag==="span" && hasClass(n,/^EOP$/i));
      if(eop && /[^ \t\r\n\u00a0]/.test(v)) bad();
      text+=v;
      if(!/[^ \t\r\n\u00a0]/.test(v)) {
        if(v && stack.some(n=>runs.has(n.tag))) {
          const boundary=runFont(stack,css);
          if(boundary) boundaryFonts.push(boundary);
        }
        continue;
      }
      const paragraph=stack.findLast(n=>/^(?:p|div|li|h[1-6])$/.test(n.tag)) || null;
      if(block!==undefined && paragraph!==block) fail("Select text from a single Word paragraph.");
      block=paragraph;
      // Word Web copies its renderer's run hierarchy; a naked browser span
      // carrying a computed CSS font is also produced by ordinary websites.
      const wr=stack.findIndex(n=>n.tag==="span" && hasClass(n,/^TextRun$/) && hasClass(n,/^SCXW\d+$/) &&
        hasClass(n,/^BCX\d+$/) && Object.hasOwn(n.a,"data-contrast"));
      const web=wr>=0 && stack.slice(wr+1).some(n=>n.tag==="span" && hasClass(n,/^NormalTextRun$/));
      const desktop=parsed.desktopWord && stack.some(n=>n.tag==="p" || hasClass(n,/^Mso[\w-]+$/i));
      const witness=web ? "word-web" : desktop ? "word-desktop" : null;
      if(!witness || (source && source!==witness)) fail("The copied text could not be identified as a Word document selection.");
      source=witness;
      const f=runFont(stack,css);
      if(!f || !enc.resolveFont(f)) fail("Word did not supply a supported font for the selection.");
      if(font && familyKey(f)!==familyKey(font)) fail("Word copied more than one font. Select a single font run.");
      font=f;
    }
    // Word may serialize the EOP space as U+00A0; respect the precise original
    // whitespace in text/plain for any replacement. Do not trim mismatches.
    if(text.replace(/\xa0/g," ")!==plain.replace(/\xa0/g," ") || !font) bad();
    if(boundaryFonts.some(b=>familyKey(b)!==familyKey(font))) fail("The selected whitespace and word use different fonts.");
    return {text:plain,token:selection[2],leading:selection[1],trailing:selection[3],font,mode:enc.resolveFont(font),source};
  }
  const escape=s=>s.replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  async function convert(input,lookup,personalTrigger) {
    const {text:original,token,leading,trailing,font,mode:detected}=inspect(input);
    const mode=["balaram","unicode","plain"].includes(input.preference) ? input.preference : detected;
    let changed;
    if(input.kind==="letter" && [...token].length===1) changed=enc.nextLetter(token,mode);
    else if(input.kind==="word") changed=(await enc.wordCandidates(token,mode,lookup,personalTrigger))[0];
    else fail("Select exactly one letter to cycle.");
    if(!changed || /[\u0000-\u001f\u007f]/u.test(changed)) fail("There is no conversion for this selection.");
    const text=leading+changed+trailing;
    return {original,text,font,mode,html:'<span style="white-space:pre-wrap;font-family:&quot;'+escape(font)+'&quot;">'+escape(text)+'</span>'};
  }
  return Object.freeze({inspect,convert});
});

if(typeof module==="object" && require.main===module) (async()=>{
  const kind=process.argv[2];
  if(!["word","letter","inspect"].includes(kind)) throw new Error("Expected word, letter, or inspect.");
  const chunks=[]; let size=0;
  for await(const bytes of process.stdin) {if((size+=bytes.length)>2*1024*1024) throw new Error("Clipboard is too large.");chunks.push(bytes);}
  const input=JSON.parse(Buffer.concat(chunks).toString("utf8"));
  const exe=process.env.KEYJAYA_WORD_LOOKUP || "/usr/lib/keyjaya/keyjaya-word-lookup";
  const query=(token,args)=>require("node:child_process").spawnSync(exe,args,
    {input:token+"\n",encoding:"utf8",timeout:3000,maxBuffer:65536});
  const personalTrigger=token=>{
    const result=query(token,["--trigger-setting"]);
    return result.status===0 ? JSON.parse(result.stdout) : null;
  };
  const lookup=token=>{
    if(!/^[\p{L}][\p{L}\p{M}]*$/u.test(token)) return [];
    const result=query(token,[]);
    if(result.error || result.status!==0) throw new Error("The local KeyJaya dictionary is unavailable.");
    return result.stdout.split("\n").filter(Boolean);
  };
  const api=module.exports;
  const out=kind==="inspect" ? api.inspect(input) : await api.convert({...input,kind},lookup,personalTrigger);
  process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write((e instanceof SyntaxError ? "Invalid clipboard metadata." : e.message)+"\n");process.exitCode=1;});
