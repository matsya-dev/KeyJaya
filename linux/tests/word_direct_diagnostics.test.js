"use strict";
const test=require("node:test"), assert=require("node:assert/strict"), vm=require("node:vm"), fs=require("node:fs"),path=require("node:path");
const script=fs.readFileSync(path.join(__dirname,"..","word-direct","diagnostics.js"),"utf8");
const tick=()=>new Promise(r=>setImmediate(r));
function start(hash) {
  let handler,n=0;
  const secret="SENSITIVE-PRIVATE-DOC", objects=new Map(), polls=[], messages=[], timers=[], queries=[];
  const selected=new Map();
  const el=id=>{
    if (!objects.has(id)) objects.set(id,{
      textContent:"",disabled:false,addEventListener(event,fn){ this[event]=fn; },
      setAttribute(k,v){ this[k]=v; }
    });
    return objects.get(id);
  };
  const doc={title:"KeyJaya for Word",getElementById:el};
  // The fixture deliberately throws if the UI attempts to inspect a tab.
  const tab=id=>({id,get url(){throw Error(secret)},get title(){throw Error(secret)}});
  const ctx={location:{hash},document:doc,crypto:{randomUUID:()=>"request-"+(++n)},
    setTimeout:fn=>timers.push(fn),chrome:{
      tabs:{query:async q=>{queries.push(JSON.stringify(q)); return q.active?[tab(11)]:[tab(11),tab(25),tab(31)];},
        sendMessage:async(id,m)=>polls.push({id,...m})},
      runtime:{id:"self",onMessage:{addListener:f=>handler=f},sendMessage:async m=>{
        messages.push(m);
        if(m.type==="keyjaya-set-tab-mode")selected.set(m.tabId,m.mode);
        return {ok:true,mode:selected.get(m.tabId)||"auto"};
      }}
    }};
  vm.runInNewContext(script,ctx);
  function reply(id,frame,s={},sender="self",nonce=polls.at(-1)?.nonce) {
    handler({type:"keyjaya-status",nonce,...s},{id:sender,tab:tab(id),frameId:frame});
  }
  return {el,doc,reply,polls,messages,timers,queries,secret,titles:()=>doc.title+"\n"+el("report").textContent+"\n"+el("setting").textContent};
}
const editor={found:true,editable:true,runs:true,markedRun:true,inEditor:true,canEdit:true,handled:true,
  focusKind:"contenteditable",gesture:"Left Ctrl tap",last:"Converted",font:"Balaram legacy",mode:"balaram"};

test("standalone scans once, ranks frames, updates after quiet time and never reads tab metadata",async()=>{
  const c=start("#inspect"); await tick(); assert.deepEqual(c.queries,["{}"]);
  assert.deepEqual(c.polls.map(m=>m.id),[11,25,31]); c.timers[0]();
  assert.equal(c.doc.title,"KeyJaya inspect | no-reply");
  c.reply(11,0,{focusKind:"child frame"}); c.reply(11,2,editor); c.reply(11,4,{found:true,editable:true,runs:true});
  await tick();
  assert.equal(c.doc.title,"KeyJaya inspect | editable | contenteditable | run | mode-balaram | balaram | ctrl-tap | handled | converted");
  assert.doesNotMatch(c.titles(),/11|25|31|SENSITIVE/);
  c.reply(25,0,editor); c.reply(25,1,{found:false,focusKind:"canvas"});
  assert.equal(c.doc.title,"KeyJaya inspect | multiple-editors"); assert.match(c.el("report").textContent,/2 × Editable/);
  assert.equal(c.el("modes").disabled,true);
  c.el("unicode").click(); assert.ok(!c.messages.some(m=>m.type==="keyjaya-set-tab-mode"));
});
test("sanitizes structural fields, ignores unrelated tabs, senders, stale nonces and opaque frames",async()=>{
  const c=start("#inspect"); await tick(); const first=c.polls[0].nonce;
  c.reply(92,0,editor); c.reply(11,1,editor,"another-extension"); c.reply(11,2,editor,"self","different-nonce");
  c.timers[0](); assert.match(c.doc.title,/no-reply/);
  const junk=Object.fromEntries(["font","gesture","last","mode","focusKind","found","editable","canEdit","editContext","runs"].map(k=>[k,c.secret]));
  c.reply(25,2,junk); assert.equal(c.doc.title,"KeyJaya inspect | no-editor | other");
  c.reply(25,2,{...junk,found:true}); assert.match(c.doc.title,/unsupported \| other \| no-caret \| mode-auto \| unknown \| none \| unhandled \| idle$/);
  c.el("refresh").click(); await tick(); c.reply(25,2,editor,"self",first); c.timers[1]();
  assert.match(c.doc.title,/no-reply/); assert.doesNotMatch(c.titles(),/SENSITIVE-PRIVATE-DOC/);
});
test("the popup addresses only the current tab; a manual choice is confirmed by the worker",async()=>{
  const c=start(""); await tick();
  assert.deepEqual(c.queries,['{"active":true,"currentWindow":true}']);
  c.reply(11,2,{...editor,mode:"auto"}); await tick();
  assert.equal(c.el("auto")["aria-pressed"],"true"); c.el("balaram").click(); await tick();
  assert.deepEqual(JSON.parse(JSON.stringify(c.messages.at(-1))),{type:"keyjaya-set-tab-mode",mode:"balaram",tabId:11});
  assert.equal(c.el("balaram")["aria-pressed"],"true"); assert.equal(c.doc.title,"KeyJaya for Word");
  assert.match(c.el("setting").textContent,/Legacy is selected/);
  assert.equal(c.polls.length,2); assert.equal(c.polls.at(-1).id,11);
});
test("standalone never silently picks a tab out of competing responders and explains unsupported editors",async()=>{
  const c=start("#inspect"); await tick(); c.reply(11,1,{focusKind:"canvas",editContext:true});
  assert.equal(c.el("modes").disabled,true);
  c.timers[0](); await tick(); c.el("unicode").click(); await tick();
  assert.match(c.el("setting").textContent,/Unicode is selected.*No supported editable text/);
  c.reply(25,0,{focusKind:"form input"}); assert.equal(c.el("modes").disabled,true);
  assert.match(c.el("setting").textContent,/More than one tab/);
});
test("explicit reload restarts only this extension and cannot loop or run from another origin",()=>{
  const pages=new Map(),storage=new Map();let count=0;
  const ctx={location:{hash:"#reload",protocol:"chrome-extension:",hostname:"abc",pathname:"/diagnostics.html"},
    chrome:{runtime:{id:"abc",reload:()=>{count++;}}},
    document:{title:"",getElementById(id){if (!pages.has(id)) pages.set(id,{});return pages.get(id);}},
    sessionStorage:{getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value)},
    setTimeout:fn=>fn()};
  vm.runInNewContext(script,ctx); assert.equal(count,1);
  vm.runInNewContext(script,ctx); assert.equal(count,1); assert.match(pages.get("report").textContent,/already requested/);
  storage.clear();ctx.location.protocol="https:"; vm.runInNewContext(script,ctx); assert.equal(count,1);
});
test("shows only aggregate passage counts and distinguishes a redraw from an unobserved one",async()=>{
  const c=start("#inspect");await tick();
  const passageCheck={selected:4,changed:3,initial:3,matched:1,original:2,phase:"redrawn",text:c.secret};
  c.reply(11,1,{...editor,passageCheck});
  assert.match(c.doc.title,/selected-4 \| changed-3 \| immediate-3 \| redrawn-1 \| original-2$/);
  assert.match(c.el("report").textContent,/saw 4 selected paragraphs.*After the editor redrew, 1 of 3.*2 showed the original/s);
  c.reply(11,1,{...editor,passageCheck:{...passageCheck,source:"page"}});
  assert.match(c.doc.title,/page-selection \| selected-4/);
  assert.match(c.el("report").textContent,/from Word’s highlighted page text/);
  c.reply(11,1,{...editor,passageCheck:{...passageCheck,source:c.secret}});
  assert.doesNotMatch(c.doc.title,/SENSITIVE-PRIVATE-DOC|page-selection/);
  c.reply(11,1,{...editor,passageCheck:{...passageCheck,phase:"no-redraw",matched:null,original:null}});
  assert.match(c.el("report").textContent,/No text redraw was observed.*could not locate/);
  for (const extra of [{selected:c.secret},{matched:4},{phase:c.secret},{original:-1}]) {
    c.reply(11,1,{...editor,passageCheck:{...passageCheck,...extra}});
    assert.doesNotMatch(c.titles(),/selected-4|SENSITIVE-PRIVATE-DOC/);
  }
});

test("requires every changed paragraph on the page to confirm a Word paste",async()=>{
  const c=start("#inspect");await tick();
  const check={selected:4,changed:4,initial:0,matched:4,original:0,phase:"redrawn",pageCount:4,pageMatched:4};
  function outcome(fields,last="Sent passage to Word") {
    c.reply(11,1,{...editor,last,handled:true,passageCheck:{...check,...fields}});
    return c.doc.title;
  }
  assert.match(outcome({}),/handled \| word-kept-the-converted-passage/);
  assert.match(outcome({pageMatched:2}),/unhandled \| word-did-not-keep-the-full-passage/);
  assert.match(outcome({pageCount:2,pageMatched:2}),/sent-passage-to-word/);
  assert.match(outcome({phase:"interrupted"}),/sent-passage-to-word/);
  assert.match(outcome({},"Word declined the edit"),/handled \| word-kept-the-converted-passage/);
});
