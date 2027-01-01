const {test}=require("node:test"), assert=require("node:assert/strict");
const fs=require("node:fs"), vm=require("node:vm"), path=require("node:path");
const self={addEventListener(){}};
const code=fs.readFileSync(path.join(__dirname,"../word-direct/worker.js"),"utf8");
test("Word editor frames share live personal triggers and release the host on last close",()=>{
  const events={}, listen=k=>({addListener:fn=>events[k]=fn});
  const id="a".repeat(32), hosts=[];
  function port(sender) {
    const handlers={};
    return {sender,name:"keyjaya-personal-triggers",messages:[],handlers,
      onMessage:{addListener:fn=>handlers.receive=fn},onDisconnect:{addListener:fn=>handlers.close=fn},
      postMessage(value){this.messages.push(JSON.parse(JSON.stringify(value)));},
      disconnect(){this.closed=true;handlers.close?.();}};
  }
  const chrome={runtime:{id,onConnect:listen("connect"),onMessage:listen("message"),connectNative(name) {
    assert.equal(name,"org.keyjaya.word_lookup"); const host=port();hosts.push(host);return host;
  }},tabs:{onActivated:listen("activate"),onUpdated:listen("update"),onRemoved:listen("remove")}};
  vm.runInNewContext(code,{self,chrome,URL,setTimeout,clearTimeout,importScripts(){}});
  const doc={id,tab:{id:7},frameId:2,origin:"https://word-edit.officeapps.live.com"};
  for (const sender of [{...doc,id:"b".repeat(32)},{...doc,origin:"https://example.invalid"}]) {
    const other=port(sender);events.connect(other);assert.equal(other.closed,true);
  }
  assert.equal(hosts.length,0);
  const one=port(doc), two=port({...doc,tab:{id:8}});
  events.connect(one);
  const first={triggers:[["SG","Śrī Guru"]]};
  hosts[0].handlers.receive(first);
  events.connect(two);
  assert.equal(hosts.length,1);assert.deepEqual(hosts[0].messages,[{watchTriggers:true}]);
  assert.deepEqual(one.messages,[first]);assert.deepEqual(two.messages,[first]);
  one.disconnect();assert.ok(!hosts[0].closed);
  hosts[0].handlers.receive({triggers:[]});
  assert.deepEqual(two.messages.at(-1),{triggers:[]});assert.equal(one.messages.length,1);
  two.disconnect();assert.equal(hosts[0].closed,true);
  const next=port(doc);events.connect(next);assert.equal(hosts.length,2);assert.deepEqual(next.messages,[]);
  hosts[1].disconnect();assert.equal(next.closed,true);
});
test("Only packaged diagnostics writes a Word tab's session setting; native receives only fixed enums",async()=>{
  const id="a".repeat(32), data={}, ports=[], sent=[], checks=[], events={};
  const listen=k=>({addListener:fn=>events[k]=fn});
  const chrome={runtime:{id,onConnect:listen("connect"),onMessage:listen("message"),connectNative(host){
    assert.equal(host,"org.keyjaya.word_focus");
    const port={onDisconnect:listen("bye"),onMessage:listen("native"),postMessage:m=>sent.push(JSON.parse(JSON.stringify(m))),disconnect(){}};
    ports.push(port);return port;
  }},storage:{session:{async get(k){return {[k]:data[k]};},async set(d){Object.assign(data,d);},async remove(k){delete data[k];}}},
  tabs:{onActivated:listen("activate"),onRemoved:listen("remove"),onUpdated:listen("update"),async sendMessage(id,msg,target){
    if (id===42) throw Error("no supported frame");
    if (msg.type==="keyjaya-probe-ribbon") {assert.equal(id,7);return {pressed:true,label:"do not return"};}
    if (msg.type==="keyjaya-recheck-typing-style") checks.push(JSON.parse(JSON.stringify([id,msg,target])));
    return {supported:true};
  }}};
  const ui={id,url:"chrome-extension://"+id+"/diagnostics.html#inspect"};
  const doc={id,tab:{id:7},frameId:0,documentId:"fixture",origin:"https://eu.word-edit.officeapps.live.com"};
  const context=vm.createContext({self,chrome,URL,setTimeout,clearTimeout,importScripts(file) {
    assert.equal(file,"shortcuts.js");
    vm.runInContext(fs.readFileSync(path.join(__dirname,"../word-direct",file),"utf8"),context);
  }});
  vm.runInContext(code,context);
  function msg(m,s) {
    return new Promise(resolve=>{
      const reply=v=>resolve(JSON.parse(JSON.stringify(v)));
      if(events.message(m,s,reply)!==true) resolve(null);
    });
  }
  const set=(tabId,mode)=>({type:"keyjaya-set-tab-mode",tabId,mode});
  assert.equal(await msg(set(7,"unicode"),doc),null);
  assert.equal(await msg(set(7,"balaram"),{...ui,id:"b".repeat(32)}),null);
  assert.equal((await msg(set(42,"balaram"),ui)).ok,false);
  assert.equal((await msg(set(7,"bogus"),ui)).ok,false);
  assert.equal((await msg(set(7,"balaram"),ui)).mode,"balaram");
  assert.equal((await msg({type:"keyjaya-frame-mode"},doc)).mode,"balaram");
  assert.equal((await msg({type:"keyjaya-frame-mode"},{...doc,tab:{id:8}})).mode,"auto");
  assert.equal(await msg({type:"keyjaya-frame-mode"},{...doc,origin:"https://other.invalid",url:"about:blank"}),null);
  assert.equal(await msg({type:"keyjaya-frame-mode"},{...doc,origin:"null",url:"https://word.cloud.microsoft/fixture"}),null);
  await msg({type:"keyjaya-word-focus",focused:true,detected:"text must be discarded",text:"private"},doc);
  assert.deepEqual(sent,[{focused:true,detected:"unknown",effective:"unknown"}]);
  events.native({active:true,settings:{version:1,mode:"unicode",paused:true,wordKey:"ControlRight",letterKey:"F8",extra:"discard"}});
  assert.equal((await msg({type:"keyjaya-frame-mode"},doc)).settings.extra,undefined);
  const format={type:"keyjaya-word-format",command:"italic"};
  assert.equal((await msg(format,doc)).ok,false);
  const undo={type:"keyjaya-word-undo",command:"remove-selection"};
  assert.equal((await msg(undo,doc)).ok,false);
  events.native({active:true,settings:{version:1,mode:"auto",paused:false,wordKey:"ControlLeft",letterKey:"Backquote",italics:false}});
  assert.equal((await msg(undo,{...doc,documentId:"previous"})).ok,false);
  assert.equal((await msg({...undo,command:"italic"},doc)).ok,false);
  assert.equal(await msg(undo,ui),null);
  assert.equal((await msg(undo,doc)).ok,true);
  assert.deepEqual(sent.at(-1),{command:"undo-remove-selection"});
  const history={...undo,command:"history"};
  assert.equal((await msg(history,{...doc,documentId:"previous"})).ok,false);
  assert.equal((await msg(history,doc)).ok,true);
  assert.deepEqual(sent.at(-1),{command:"undo-history"});

  events.native({active:true,settings:{version:1,mode:"balaram",paused:false,wordKey:"ControlLeft",letterKey:"Backquote",italics:true}});
  assert.equal((await msg(format,{...doc,frameId:3})).ok,false);
  assert.equal((await msg({...format,command:"arbitrary"},doc)).ok,false);
  assert.equal(await msg(format,ui),null);
  assert.equal((await msg(format,doc)).ok,true);
  assert.deepEqual(sent.at(-1),{command:"italic"});
  const wake={type:"keyjaya-word-ribbon-enabled",tabId:42,command:"italic"};
  const ribbonFrame={...doc,frameId:3,documentId:"toolbar"};
  await msg(wake,ribbonFrame);
  assert.equal(checks.length,0);
  const ribbon={type:"keyjaya-read-word-italic",tabId:42};
  assert.deepEqual(await msg(ribbon,doc),{pressed:true});
  assert.deepEqual(await msg(ribbon,{...doc,frameId:3}),{});
  await msg(wake,{...ribbonFrame,tab:{id:8}});
  await msg(wake,{...ribbonFrame,origin:"https://example.invalid"});
  assert.equal(checks.length,0);
  await msg(wake,ribbonFrame);
  assert.deepEqual(checks,[[7,{type:"keyjaya-recheck-typing-style"},{frameId:0,documentId:"fixture"}]]);
  events.activate({tabId:8});
  await msg(wake,ribbonFrame);
  assert.equal(checks.length,1);
  assert.deepEqual(await msg(ribbon,doc),{});
  assert.deepEqual(sent.at(-1),{focused:false});
  events.remove(7);
  assert.equal((await msg({type:"keyjaya-frame-mode"},doc)).mode,"auto");
});

test("Word sends one explicit dictionary token to the local lookup host",async()=>{
  const id="a".repeat(32), calls=[], events={};let answer={candidates:["rāja","rājā"]};
  const listen=k=>({addListener:fn=>events[k]=fn});
  const chrome={runtime:{id,onConnect:listen("connect"),onMessage:listen("message"),async sendNativeMessage(host,payload){
    calls.push([host,JSON.parse(JSON.stringify(payload))]); if(answer instanceof Error)throw answer;return answer;
  }},tabs:{onActivated:listen("activate"),onUpdated:listen("update"),onRemoved:listen("remove")}};
  const context=vm.createContext({self,chrome,URL,setTimeout,clearTimeout,importScripts(file) {
    assert.equal(file,"shortcuts.js");
    vm.runInContext(fs.readFileSync(path.join(__dirname,"../word-direct",file),"utf8"),context);
  }});
  vm.runInContext(code,context);
  async function msg(m,s) {
    return new Promise(r=>{if(events.message(m,s,x=>r(JSON.parse(JSON.stringify(x))))!==true)r(null);});
  }
  const doc={id,tab:{id:7},frameId:2,origin:"https://word-edit.officeapps.live.com"};
  const req={type:"keyjaya-word-candidates",token:"raja",paragraph:"should never reach the helper"};
  assert.deepEqual(await msg(req,doc),{ok:true,candidates:["rāja","rājā"]});
  assert.deepEqual(calls,[["org.keyjaya.word_lookup",{token:"raja"}]]);
  for(const token of ["",null,"a\nb","a b","x".repeat(97),{}])
    assert.deepEqual(await msg({...req,token},doc),{ok:false});
  assert.equal(await msg(req,{...doc,origin:"https://example.invalid"}),null);
  assert.equal(calls.length,1);
  answer={candidates:["rāja","rājā"],italic:true,current:false};
  assert.deepEqual(await msg(req,doc),{ok:true,...answer});
  answer=new Error("unavailable");assert.deepEqual(await msg(req,doc),{ok:false});
  answer={candidates:["bad\nvalue"]};assert.deepEqual(await msg(req,doc),{ok:false});

  const reference="CC1.17.1-200R", scripture={type:"keyjaya-scripture",reference};
  answer={passage:"first\nsecond"};
  assert.deepEqual(await msg({...scripture,paragraph:"private"},doc),{ok:true,...answer});
  assert.deepEqual(calls.at(-1),["org.keyjaya.word_lookup",{reference}]);
  const sent=calls.length;
  assert.equal(await msg(scripture,{...doc,origin:"https://example.invalid"}),null);
  assert.deepEqual(await msg({...scripture,reference:"a paragraph"},doc),{ok:false});
  assert.equal(calls.length,sent);
  for (const passage of ["", "bad\0text", "a".repeat(200001)]) {
    answer={passage};assert.deepEqual(await msg(scripture,doc),{ok:false});
  }
  const styled={...scripture,autoItalics:true};
  answer={runs:[["verse",true],["\n\ntranslation\n\ncitation",false]]};
  assert.deepEqual(await msg(styled,doc),{ok:true,...answer});
  assert.deepEqual(calls.at(-1),["org.keyjaya.word_lookup",{styledReference:reference}]);
  for (const runs of [[],[["text",1]],[["",false]],[["bad\0text",true]],[["a".repeat(200000),true],["b",false]]]) {
    answer={runs};assert.deepEqual(await msg(styled,doc),{ok:false});
  }
});
