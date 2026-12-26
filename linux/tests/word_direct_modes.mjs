// Private Chromium accepts only synthetic fixture responses on an isolated pipe.
// Nothing connects to Microsoft, the user's browser profile, or the desktop.
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import crypto from "node:crypto";
import {spawn} from "node:child_process";
import {fileURLToPath} from "node:url";
import assert from "node:assert/strict";

const base=path.resolve(path.dirname(fileURLToPath(import.meta.url)),"..");
const dir=fs.mkdtempSync(path.join(os.tmpdir(),"keyjaya-word-modes-"));
const ext=path.join(dir,"extension");
// Exercise the generated extension that users install.
const bundle=path.resolve(process.argv[2] || path.join(base,"build/word-direct-extension"));
const previous=process.argv[3] && path.resolve(process.argv[3]);
fs.cpSync(previous || bundle,ext,{recursive:true});
const id=crypto.createHash("sha256").update(ext).digest("hex").slice(0,32).replace(/./g,c=>String.fromCharCode(97+parseInt(c,16)));
const cfg={version:1,mode:"auto",paused:false,wordKey:"ControlLeft",letterKey:"Backquote"};
const cfgPath=path.join(dir,"test-config.json"), host=path.join(dir,"focus-host");
const writeConfig=async changes=>{Object.assign(cfg,changes);fs.writeFileSync(cfgPath,JSON.stringify(cfg));};
await writeConfig({});
fs.writeFileSync(host, '#!/usr/bin/python3\n'+
  'import json,struct,sys\nwhile True:\n    n=sys.stdin.buffer.read(4)\n    if len(n)!=4:break\n    m=json.loads(sys.stdin.buffer.read(struct.unpack("=I",n)[0]))\n'+
  '    assert set(m) <= {"focused","detected","effective"}\n    reply=json.dumps({"active":m["focused"],"settings":json.load(open('+JSON.stringify(cfgPath)+'))}).encode()\n'+
  '    sys.stdout.buffer.write(struct.pack("=I",len(reply))+reply); sys.stdout.buffer.flush()\n', {mode:0o700});
const profile=path.join(dir,"profile"), registry=path.join(profile,"NativeMessagingHosts");
fs.mkdirSync(registry,{recursive:true});
fs.writeFileSync(path.join(registry,"org.keyjaya.word_focus.json"),JSON.stringify({name:"org.keyjaya.word_focus",description:"Private Word test host",path:host,type:"stdio",allowed_origins:["chrome-extension://"+id+"/"]}));
const lookupHost=path.join(dir,"lookup-host");
fs.writeFileSync(lookupHost, "#!/usr/bin/python3\n"+fs.readFileSync(path.join(base,"tests/word_lookup_delay_fixture.py"),"utf8"),{mode:0o700});
fs.writeFileSync(path.join(registry,"org.keyjaya.word_lookup.json"),JSON.stringify({name:"org.keyjaya.word_lookup",description:"Private deferred lookup",path:lookupHost,type:"stdio",allowed_origins:["chrome-extension://"+id+"/"]}));
let chromium,seq=0;
const waiting=new Map(),handlers=new Map();
function call(method,params={},sessionId) {
  const id=++seq;
  return new Promise((ok,no)=>{
    const timeout=setTimeout(()=>no(Error("Private browser timeout "+method)),7000);
    waiting.set(id,m=>{clearTimeout(timeout);m.error ? no(Error(m.error.message)) : ok(m.result);});
    chromium.stdio[3].write(JSON.stringify({id,method,params,sessionId})+"\0");
  });
}
function launchBrowser(){
  chromium=spawn("chromium",["--headless","--ozone-platform=headless","--no-first-run","--no-default-browser-check",
    "--disable-background-networking","--disable-component-update","--disable-sync","--disable-gpu","--disable-dev-shm-usage","--password-store=basic",
    "--host-resolver-rules=MAP * ~NOTFOUND","--no-proxy-server","--remote-debugging-pipe","--user-data-dir="+profile,
    "--load-extension="+ext,"--disable-extensions-except="+ext,"about:blank"],
    {stdio:["ignore","ignore","ignore","pipe","pipe"],env:{PATH:"/usr/bin",LANG:"C.UTF-8",HOME:dir,XDG_CONFIG_HOME:dir}});
  let buffer="";
  chromium.stdio[4].setEncoding("utf8");
  chromium.stdio[4].on("data",chunk=>{buffer+=chunk;let i;
    while((i=buffer.indexOf("\0"))>=0){const m=JSON.parse(buffer.slice(0,i));buffer=buffer.slice(i+1);
      if(m.id){waiting.get(m.id)?.(m);waiting.delete(m.id);} else handlers.get(m.sessionId)?.(m);
    }
  });
}
async function closeBrowser(){
  if (!chromium || chromium.exitCode!==null) return;
  const done=new Promise(ok=>chromium.once("exit",ok));
  await call("Browser.close").catch(()=>{});
  await Promise.race([done,pause(3000)]);
  if(chromium.exitCode===null && chromium.signalCode===null) {chromium.kill();await done;}
  handlers.clear();
}
const pause=ms=>new Promise(r=>setTimeout(r,ms));
const fixture='<!doctype html><meta charset=utf-8><div id=WACViewPanel_EditingElement contenteditable=true><p>K</p></div><script>'+
  'const root=document.querySelector("div");window.ready=true;window.setup=(text="K",kind="plain")=>{const p=document.createElement("p");root.replaceChildren(p);'+
  'let host=p;if(kind==="toolbar"){host=document.createElement("span");host.setAttribute("role","toolbar");p.append(host);}'+
  'if(kind==="ScaGoudy" || kind==="Calibri"){const run=document.createElement("span");run.className="TextRun";run.style.fontFamily=kind;'+
  'host=document.createElement("span");host.className="NormalTextRun";run.append(host);p.append(run);}'+
  'host.textContent=text;root.focus();getSelection().collapse(host.firstChild,text.length);return true;};setup();</script>';
const origin="https://eu.word-edit.officeapps.live.com";
async function tab(url,mock=false){
  const {targetId}=await call("Target.createTarget",{url:"about:blank"});
  const {sessionId}=await call("Target.attachToTarget",{targetId,flatten:true});
  const send=(m,p={})=>call(m,p,sessionId);
  if(mock){handlers.set(sessionId,m=>{if(m.method==="Fetch.requestPaused"){
    const {requestId,request}=m.params;
    send("Fetch.fulfillRequest",{requestId,responseCode:request.url===origin+"/fixture"?200:404,
      responseHeaders:[{name:"Content-Type",value:"text/html;charset=utf-8"}],body:Buffer.from(request.url===origin+"/fixture"?fixture:"").toString("base64")}).catch(()=>{});
  }});await send("Fetch.enable",{patterns:[{urlPattern:"*"}]});}
  await send("Page.navigate",{url});
  const js=async expression=>{
    const r=await send("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});
    if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||"Fixture script failed");
    return r.result.value;
  };
  return {js,send,activate:()=>send("Page.bringToFront"),targetId};
}
async function until(fn,desc){for(let i=0;i<70;i++){if(await fn())return;await pause(70);}throw Error(desc);}
const eKey={ControlLeft:["Control",17,1],ControlRight:["Control",17,2],Backquote:["`",192,0],F8:["F8",119,0],Backspace:["Backspace",8,0]};
async function tap(t,code){
  const [key,virtual,location]=eKey[code];
  for(const type of ["rawKeyDown","keyUp"])
    await t.send("Input.dispatchKeyEvent",{type,key,code,location,windowsVirtualKeyCode:virtual,nativeVirtualKeyCode:virtual,
      modifiers:type==="rawKeyDown" && key==="Control"?2:0});
}
async function textIs(t,str,desc){await until(async()=>await t.js('root.textContent')===str,desc);}
async function pressMode(ui,mode){
  await ui.activate();
  await until(async()=>await ui.js('!!document.getElementById("modes") && !document.getElementById("modes").disabled'),"Mode controls did not enable");
  const pt=await ui.js('(()=>{const r=document.getElementById('+JSON.stringify(mode)+').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()');
  for(const type of ["mousePressed","mouseReleased"]) await ui.send("Input.dispatchMouseEvent",{type,...pt,button:"left",clickCount:1});
  await until(async()=>await ui.js('document.getElementById('+JSON.stringify(mode)+').getAttribute("aria-pressed")==="true"'),"Mode not saved");
}
async function readyWorker() {
  const url="chrome-extension://"+id+"/diagnostics.html#worker";
  const status=await tab(url);
  // Startup can briefly return Chromium's own error document.
  await until(async()=>{
    if (await status.js('!!document.getElementById("report")')) return true;
    await status.send("Page.navigate",{url});
    return false;
  },"Extension status page unavailable");
  await until(()=>status.js('document.title==="KeyJaya Word worker ready"'),"Wrong running worker");
  return status.js('chrome.runtime.getManifest().version');
}
try {
  // Keep the profile and unpacked extension path stable across the upgrade.
  const manifestPath=path.join(ext,"manifest.json");
  const current=JSON.parse(fs.readFileSync(path.join(bundle,"manifest.json"),"utf8"));
  const oldVersion=previous ? JSON.parse(fs.readFileSync(manifestPath,"utf8")).version : "0.1.7";
  if (previous) {
    launchBrowser();
    assert.equal(await readyWorker(),oldVersion);
  } else {
    fs.writeFileSync(manifestPath,JSON.stringify({...current,version:"0.1.7",background:{service_worker:"worker.js"}}));
    fs.writeFileSync(path.join(ext,"worker.js"),
      'chrome.runtime.onMessage.addListener((m,s,reply)=>{if(m.type==="legacy-worker-check")reply("0.1.7");});');
    launchBrowser();
    const legacy=await tab("chrome-extension://"+id+"/diagnostics.html#worker");
    await until(()=>legacy.js('!!globalThis.chrome?.runtime?.id'),"Previous extension failed to load");
    assert.equal(await legacy.js('chrome.runtime.sendMessage({type:"legacy-worker-check"})'),"0.1.7");
  }
  await closeBrowser();
  fs.rmSync(ext,{recursive:true});
  fs.cpSync(bundle,ext,{recursive:true});
  launchBrowser();
  assert.equal(await readyWorker(),current.version);
  console.log("PASS running background worker upgraded from "+oldVersion+" to "+current.version+" in the existing browser profile");
  const word=await tab(origin+"/fixture",true);
  await until(()=>word.js("window.ready===true"),"Word local fixture missing");
  const ui=await tab("chrome-extension://"+id+"/diagnostics.html#inspect");
  await pressMode(ui,"balaram");
  assert.equal(await ui.js('document.getElementById("balaram").textContent.trim()'),"Legacy");
  await word.activate();await word.js('setup("K")');
  await tap(word,"ControlLeft");await textIs(word,"Kåñëa","forced Balaram on unstyled native paragraph");
  await word.send("Page.reload");await until(()=>word.js("window.ready===true"),"Reload failed");await pause(200);
  await tap(word,"ControlLeft");await textIs(word,"Kåñëa","Mode did not survive reload");
  await word.js('setup("s")');await tap(word,"Backquote");await textIs(word,"ñ","forced Balaram cycle");
  await pressMode(ui,"plain");await word.activate();await word.js('setup("SP","ScaGoudy")');
  await tap(word,"ControlLeft");await textIs(word,"Srila Prabhupada","tab override for unaccented short triggers");
  assert.equal(await word.js('getComputedStyle(getSelection().focusNode.parentElement).fontFamily'),"ScaGoudy");
  await tap(word,"Backspace");await textIs(word,"SP","undo the unaccented expansion");
  await pressMode(ui,"unicode");await word.activate();await word.js('setup("K")');
  await tap(word,"ControlLeft");await textIs(word,"Kṛṣṇa","forced Unicode");
  await word.js('setup("K","toolbar")');await tap(word,"ControlLeft");await textIs(word,"K","toolbar exclusion");
  const second=await tab(origin+"/fixture",true);await until(()=>second.js("window.ready===true"),"Second local fixture missing");
  await pause(200);await tap(second,"ControlLeft");await textIs(second,"K","Second tab must stay Auto");
  // Word can redraw a multiword expansion as separate normal/proofing spans
  // between the Ctrl release and Backspace. Keep the same caret and font.
  for (const changedNeighbor of [false,true]) {
    await second.js('setup("left SG7 right","ScaGoudy"); getSelection().collapse(root.querySelector(".NormalTextRun").firstChild,8)');
    await tap(second,"ControlLeft");
    await textIs(second,"left Çré Guru right","SG7 must expand in the detected legacy font");
    await second.js(`(async()=>{
      const run=root.querySelector(".TextRun"), parent=run.firstElementChild;
      const proof=document.createElement("span");
      proof.className="SpellingErrorV2Themed";
      proof.textContent="Çré";
      const end=document.createTextNode("\u00a0Guru");
      parent.replaceChildren(document.createTextNode(${JSON.stringify(changedNeighbor ? "LEFT " : "left ")}),
        proof,end,document.createTextNode(" right"));
      getSelection().collapse(end,end.length);
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    })()`);
    await tap(second,"Backspace");
    const expected=changedNeighbor ? "LEFT Çré Gur right" : "left SG7 right";
    const visibleText=()=>second.js('root.textContent.replaceAll("\\u00a0"," ")');
    assert.equal(await visibleText(),expected,"Backspace after a Word proofing redraw");
    if (!changedNeighbor) {
      await second.send("Input.insertText",{text:"!"});
      assert.equal(await visibleText(),"left SG7! right","caret after the restored short trigger");
    }
  }
  await word.activate();await word.js('setup("K")');
  await writeConfig({mode:"balaram",wordKey:"ControlRight",letterKey:"F8"});await pause(1300);
  await tap(word,"ControlLeft");await textIs(word,"K","nonconfigured Ctrl side converted");
  await tap(word,"ControlRight");await textIs(word,"Kåñëa","global Balaram must override tab Unicode");
  await word.js('setup("s")');await tap(word,"F8");await textIs(word,"ñ","configured F8 cycle");
  await writeConfig({wordKey:"Ctrl+F9",letterKey:"Alt+L"});await pause(1300);
  async function chord(code,key,virtual,modCode,modifier,mask) {
    const vk=modifier==="Control"?17:18;
    for (const [type,k,c,v,m] of [["rawKeyDown",modifier,modCode,vk,mask],["rawKeyDown",key,code,virtual,mask],
          ["keyUp",key,code,virtual,mask],["keyUp",modifier,modCode,vk,0]]) {
      await word.send("Input.dispatchKeyEvent",{type,key:k,code:c,windowsVirtualKeyCode:v,modifiers:m});
    }
  }
  await word.js('setup("K","ScaGoudy")');
  await tap(word,"ControlRight");await textIs(word,"K","old word shortcut");
  await chord("F9","F9",120,"ControlLeft","Control",2);await textIs(word,"Kåñëa","recorded word shortcut in ScaGoudy");
  await tap(word,"Backspace");await textIs(word,"K","undo custom word shortcut");
  await word.js('setup("s","ScaGoudy")');
  await chord("KeyL","l",76,"AltLeft","Alt",1);await textIs(word,"ñ","recorded letter shortcut in ScaGoudy");
  await tap(word,"Backspace");await textIs(word,"s","undo custom letter shortcut");
  await writeConfig({wordKey:"ControlRight",letterKey:"F8"});await pause(1300);
  await writeConfig({paused:true});await pause(1300);
  await tap(word,"Backspace");await textIs(word,"","Paused Backspace must delete rather than undo");
  await word.js('setup("K")');await tap(word,"ControlRight");await textIs(word,"K","Paused Ctrl must pass through");
  await writeConfig({paused:false,mode:"auto"});await pause(1300);
  await tap(word,"ControlRight");await textIs(word,"Kṛṣṇa","unpause with Auto restores tab choice");
  // The private helper yields its answer only when this test releases it.
  // Each token is unique so a worker is free to cache already served words.
  async function lookup(token) {
    await word.js('setup('+JSON.stringify(token)+')'); await tap(word,"ControlRight");
    await until(()=>fs.existsSync(path.join(dir,"asked-"+token)),"Missing private lookup for "+token);
  }
  async function finish(token) {
    fs.writeFileSync(path.join(dir,"allow-"+token),"");
    await until(()=>fs.existsSync(path.join(dir,"replied-"+token)), "Private host did not reply for "+token);
    // Let worker and renderer consume a response that should cause no edit.
    await pause(120);
  }
  await lookup("raja");
  // User input restored the exact prior text and caret. A text comparison
  // alone could allow the delayed lookup to change this new editing intent.
  await word.send("Input.insertText",{text:"x"});await textIs(word,"rajax","inserted while lookup pending");
  await tap(word,"Backspace");await textIs(word,"raja","restored before delayed reply");
  await finish("raja");assert.equal(await word.js("root.textContent"),"raja");

  await lookup("rama");await lookup("mandala");await finish("mandala");
  await textIs(word,"maṇḍala","latest gesture did not convert");
  await finish("rama");assert.equal(await word.js("root.textContent"),"maṇḍala");
  await tap(word,"Backspace");await textIs(word,"mandala","stale reply replaced the active undo");

  await lookup("gita");await writeConfig({mode:"balaram"});
  await pause(1300);await finish("gita");assert.equal(await word.js("root.textContent"),"gita");
  await writeConfig({italics:true,spelling:true,contractions:true});await pause(1300);
  const isItalic=()=>word.js('getComputedStyle(root.querySelector("p").firstChild.nodeType===3 ? root.querySelector("p") : root.querySelector("p").firstElementChild).fontStyle==="italic"');
  function insertKey(key,code,virtual) {
    return word.send("Input.dispatchKeyEvent",{type:"keyDown",key,code,text:key,windowsVirtualKeyCode:virtual})
      .then(()=>word.send("Input.dispatchKeyEvent",{type:"keyUp",key,code,windowsVirtualKeyCode:virtual}));
  }
  for (const [source,result] of [["teh","the"],["Dont","Don’t"],["can't","can’t"],['"teh"','"the"'],["well","well"]]) {
    await word.js('setup('+JSON.stringify(source)+')');await insertKey(" ","Space",32);
    assert.equal((await word.js("root.textContent")).replace(/\u00a0/g," "),result+" ");
    await tap(word,"Backspace");await textIs(word,result,"Backspace after completion");
  }
  for (const mode of ["balaram","unicode"]) {
    await writeConfig({mode});await pause(1300);
    fs.writeFileSync(path.join(dir,"allow-guru"),"");
    await word.js('setup("guru")');await tap(word,"ControlRight");
    await until(isItalic,"Unchanged loanword did not receive italics");
    await tap(word,"Backspace");await textIs(word,"guru","style-only undo");
    assert.equal(await isItalic(),false);
    await word.js('setup("raja")');await tap(word,"ControlRight");
    const text=mode==="unicode" ? "rāja" : "räja";
    await textIs(word,text,"styled dictionary conversion");
    assert.equal(await isItalic(),true);
    await tap(word,"ControlRight");await textIs(word,mode==="unicode" ? "rājā" : "räjä","styled cycle");
    await tap(word,"Backspace");await textIs(word,"raja","styled word undo");
    assert.equal(await isItalic(),false);
    await word.js('setup("guru")');await tap(word,"ControlRight");
    await until(isItalic,"second style-only edit");
    await insertKey("!","Digit1",49);await textIs(word,"guru!","caret at end of styled word");
    assert.equal(await word.js('getComputedStyle(getSelection().focusNode.parentElement).fontStyle'),"normal");
    fs.writeFileSync(path.join(dir,"allow-Krishna"),"");
    await word.js('setup("Krishna")');await tap(word,"ControlRight");
    await textIs(word,mode==="unicode"?"Kṛṣṇa":"Kåñëa","proper name spelling");
    assert.equal(await isItalic(),false);
  }
  await pressMode(ui,"auto");await word.activate();await writeConfig({mode:"auto",wordKey:"ControlLeft"});await pause(1300);
  for (const [font,stored] of [["ScaGoudy","räja"],["Calibri","rāja"]]) {
    await word.js('setup("raja",'+JSON.stringify(font)+')');await tap(word,"ControlLeft");
    await textIs(word,stored,"font-aware styled conversion in "+font);
    assert.equal(await word.js('getComputedStyle(getSelection().focusNode.parentElement).fontStyle'),"italic");
    assert.equal(await word.js('getComputedStyle(getSelection().focusNode.parentElement).fontFamily'),font);
    await tap(word,"Backspace");await textIs(word,"raja","undo in original font");
    assert.equal(await word.js('getComputedStyle(getSelection().focusNode.parentElement).fontStyle'),"normal");
    await tap(word,"ControlLeft");await textIs(word,stored,"repeat conversion in "+font);
    await insertKey("!","Digit1",49);await textIs(word,stored+"!","punctuation after the converted word");
    assert.equal(await word.js('getComputedStyle(getSelection().focusNode.parentElement).fontStyle'),"normal");
  }
  await writeConfig({mode:"plain"});await pause(1300);
  await word.js('setup("raja","ScaGoudy")');await tap(word,"ControlLeft");
  await until(()=>word.js('getComputedStyle(getSelection().focusNode.parentElement).fontStyle==="italic"'),"plain spelling with editorial italics");
  await textIs(word,"raja","editorial italics retain ordinary spelling in No diacritics mode");
  await writeConfig({mode:"auto"});await pause(1300);
  for (const anchor of ["paragraph","end marker","direct text"]) {
    await word.js(`(() => {
      setup("raja","ScaGoudy");
      const p=root.querySelector("p"), run=p.querySelector(".TextRun"), inner=run.firstElementChild;
      inner.classList.add("SpellingErrorV2Themed");
      run.style.fontFamily="WordVisi_MSFontService, ScaGoudy, ScaGoudy_EmbeddedFont, sans-serif";
      run.style.fontStyle="normal";
      const marker=document.createElement("span");marker.className="EOP";
      marker.append("\\u200b");p.append(marker);
      if (${JSON.stringify(anchor)}==="paragraph") getSelection().collapse(p,1);
      else if (${JSON.stringify(anchor)}==="end marker") getSelection().collapse(marker.firstChild,0);
      else {run.replaceChildren(inner.firstChild);getSelection().collapse(run.firstChild,4);}
    })()`);
    // Changing the desktop setting is observable only if the Word frame
    // continues to own the keyboard at this precise caret.
    await writeConfig({paused:true});await pause(950);
    await tap(word,"ControlLeft");assert.equal(await word.js("root.textContent"),"raja\u200b","pause lost at "+anchor);
    await writeConfig({paused:false});await pause(950);
    await tap(word,"ControlLeft");await textIs(word,"räja\u200b","Balaram conversion at "+anchor);
    assert.equal(await word.js('getComputedStyle(getSelection().focusNode.parentElement).fontStyle'),"italic",anchor);
    await insertKey("!","Digit1",49);await textIs(word,"räja!\u200b","caret after styled "+anchor);
    assert.equal(await word.js('getComputedStyle(getSelection().focusNode.parentElement).fontStyle'),"normal",anchor);
  }
  console.log("PASS proofing runs, paragraph and end-marker carets, focus handoff, and upright punctuation");
  for (const [font, stored] of [["ScaGoudy","räja"],["Calibri","rāja"]]) {
    await word.js(`(() => {
      setup("raja", ${JSON.stringify(font)});
      root.addEventListener("input", function repaint(e) {
        if (e.inputType!=="insertText") return;
        root.removeEventListener("input",repaint);
        const p=root.querySelector("p"), copy=p.cloneNode(true);
        const offset=getSelection().focusOffset;
        p.replaceWith(copy);
        getSelection().collapse(copy.querySelector(".NormalTextRun").firstChild,offset);
      });
    })()`);
    await tap(word,"ControlLeft");await textIs(word,stored,"converted text after Word replaces a paragraph");
    assert.equal(await word.js('getComputedStyle(getSelection().focusNode.parentElement).fontStyle'),"italic",
      "converted word lost italics when the editor rebuilt its paragraph");
    await tap(word,"Backspace");await textIs(word,"raja","styled undo after a paragraph rebuild");
  }
  for (const [font,stored] of [["ScaGoudy","räja"],["Calibri","rāja"]]) {
    // This editor saves formatting only through its model's editing intent.
    // Persist the range and rebuild from that model, independent of live CSS.
    await word.js(`(() => {
      setup("raja",${JSON.stringify(font)});
      const p=root.querySelector("p"), text=root.querySelector(".NormalTextRun").firstChild;
      text.data="raja raja.";getSelection().collapse(text,8);
      root.addEventListener("beforeinput",function format(e) {
        if(e.inputType!=="formatItalic") return;
        root.removeEventListener("beforeinput",format); e.preventDefault();
        const [r]=e.getTargetRanges();
        if(!r || r.startContainer!==r.endContainer || r.startContainer.parentElement.closest("p")!==p)
          throw Error("Missing target range");
        const model={text:p.textContent,font:${JSON.stringify(font)},start:r.startOffset,end:r.endOffset};
        sessionStorage.setItem("saved-style",JSON.stringify(model));
        const range=getSelection().getRangeAt(0), em=document.createElement("em");
        range.surroundContents(em);getSelection().collapse(em.firstChild,em.firstChild.length);
      });
    })()`);
    await tap(word,"ControlLeft");await textIs(word,"raja "+stored+".","model-managed conversion");
    await until(()=>word.js('sessionStorage.getItem("saved-style")!==null'),"Word received no formatting command");
    const saved=await word.js('JSON.parse(sessionStorage.getItem("saved-style"))');
    assert.deepEqual(saved,{text:"raja "+stored+".",font,start:5,end:9});
    await word.send("Page.reload");await until(()=>word.js("window.ready===true"),"model editor reload");
    const restored=await word.js(`(() => {
      const m=JSON.parse(sessionStorage.getItem("saved-style"));sessionStorage.removeItem("saved-style");
      setup(m.text,m.font);const n=root.querySelector(".NormalTextRun").firstChild,range=document.createRange();
      range.setStart(n,m.start);range.setEnd(n,m.end);const em=document.createElement("em");range.surroundContents(em);
      return [em.textContent,getComputedStyle(em).fontStyle,getComputedStyle(em).fontFamily,
        getComputedStyle(em.previousSibling.parentElement).fontStyle,getComputedStyle(em.nextSibling.parentElement).fontStyle];
    })()`);
    assert.deepEqual(restored,[stored,"italic",font,"normal","normal"]);
  }
  console.log("PASS rebuilt paragraphs, document-model format commands, duplicate words, and saved italic range in ScaGoudy and Calibri");
  console.log("PASS completion, editorial italics, names, style-only undo, cycle and following punctuation in both encodings");
  console.log("PASS late lookup is cancelled by typing, an overlapping Ctrl gesture or a changed font mode");
  console.log("PASS regional host, user mode buttons, unstyled paragraph, Balaram and Unicode, reload, tab isolation, toolbar exclusion, global mode, remapped gestures, pause and resume");
} finally {
  await closeBrowser();
  fs.rmSync(dir,{recursive:true,force:true});
}
