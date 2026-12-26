"use strict";
const {test}=require("node:test"), a=require("node:assert/strict"), path=require("node:path");
const {spawnSync}=require("node:child_process"), api=require("./clipboard.js");
const c="SCXW183023 BCX0";
function run(text,font="ScaGoudy",extra="",inner="") {
  return '<span data-contrast="auto" xml:lang="EN-US" lang="EN-US" class="TextRun '+c+'" style="font-family:'+font+', '+font.replace(/ /g,"")+'_EmbeddedFont, sans-serif;'+extra+'"><span class="NormalTextRun '+c+'" style="'+inner+'">'+text+'</span></span>';
}
const eop=(s="&nbsp;", f="ScaGoudy")=>'<span class="EOP Selected '+c+'" data-ccp-props="{}" style="font-family:'+f+',sans-serif;">'+s+'</span>';
const stub=()=>a.fail("Unexpected lookup");
const inspect=(html,plain)=>api.inspect({html,plain});
const convert=(html,plain,kind="word",lookup=stub)=>api.convert({html,plain,kind},lookup);

test("personal Word selection expansions retain the source font and escape the saved text",async()=>{
  const result=await api.convert({html:run("QJ7"),plain:"QJ7",kind:"word"},stub,
    async key=>key==="QJ7" ? "Rāma & Kṛṣṇa" : null);
  a.equal(result.text,"Räma & Kåñëa"); a.ok(result.html.includes("Räma &amp; Kåñëa"));
});

test("observed Word Web run and EOP preserve the exact trailing U+0020",async()=>{
  const html=run("K")+eop(); const src=inspect(html,"K ");
  a.deepEqual([src.token,src.font,src.mode,src.source],["K","ScaGoudy","balaram","word-web"]);
  const out=await convert(html,"K ");
  a.equal(out.original,"K ");a.equal(out.text,"Kåñëa ");
  a.equal(out.html,'<span style="white-space:pre-wrap;font-family:&quot;ScaGoudy&quot;">Kåñëa </span>');
  a.equal((await convert(run(" s","ScaGoudy Unicode")+eop("&nbsp;","ScaGoudy Unicode")," s\xa0","letter")).text," ṣ\xa0");
  a.throws(()=>inspect(run("K")+eop(),"K"),/verified/);
  a.throws(()=>inspect(run("K")+eop("&nbsp;","Aptos"),"K "),/different fonts/);
});
test("same font across runs and different explicit Unicode and legacy families",async()=>{
  a.equal((await convert(run("S")+run("P"),"SP")).text,"Çréla Prabhupäda");
  a.equal((await convert(run("K","ScaGoudy Unicode"),"K")).text,"Kṛṣṇa");
  a.equal((await convert(run("s"),"s","letter")).text,"ñ");
  a.throws(()=>inspect("<p>"+run("S")+"</p><p>"+run("P")+"</p>","SP"),/single Word paragraph/);
  a.throws(()=>inspect(run("S")+run("P","Aptos"),"SP"),/more than one font/);
  a.throws(()=>inspect(run("S","Arial")+run("P","Aptos"),"SP"),/more than one font/);
  a.throws(()=>inspect(run("K","Indevr 20"),"K"),/supported font/);
});
test("desktop Word style sheet and CF_HTML fragment inherit a run font",async()=>{
  const html='<html xmlns:w="urn:schemas-microsoft-com:office:word"><head><style><!-- p.MsoNormal, li.MsoNormal {margin:0;font-family:"ScaGoudy",serif} p.MsoNormal span.em {font:italic 12pt Aptos} --></style></head><body style="font-family:Wrong"><p class=MsoNormal>before<!--StartFragment--><span>K</span><!--EndFragment-->outside</p></body></html>';
  const header='Version:1.0\r\nStartHTML:00000097\r\nEndHTML:00003400\r\n';
  a.equal(inspect(header+html,"K").source,"word-desktop");
  a.equal((await convert(html,"K")).text,"Kåñëa");
  a.equal((await convert(html.replace("<span>K","<span class=em>K"),"K")).text,"Kṛṣṇa");
  a.throws(()=>inspect(html.replace('font-family:"ScaGoudy",serif','margin-top:10px'),"K"),/supported font/);
});
test("Word evidence, document defaults, clip consistency and active elements",()=>{
  for(const html of ['<span style="font-family:ScaGoudy">K</span>',
    '<html><body style="font-family:ScaGoudy"><p>K</p></body></html>',
    '<p class=MsoNormal style="font-family:ScaGoudy">K</p>',
    run("K").replace("NormalTextRun", "AnythingElse"),
    run("K").replace('data-contrast="auto"','title="TextRun"'),
    run("K").replace("font-family:ScaGoudy, ScaGoudy_EmbeddedFont, sans-serif","font-family:var(--x)"),
    run("K","ScaGoudy","mso-ascii-font-family:Aptos"),
    run("K","ScaGoudy","","font-family:initial"),
    '<script>var x=1</script>'+run("K"),
    '<a href="https://example.com">'+run("K")+'</a>',
    '<form>'+run("K")+'</form>',
    run("K").replace('data-contrast=', 'onclick="evil()" data-contrast='),
    run("K","ScaGoudy","","display:none"),run("K")+run("secret"),
    run("K")+eop("Not whitespace"),run("K").replace("</span>","</b>"),
    '<style>@import url(elsewhere)</style>'+run("K"),
  ]) a.throws(()=>inspect(html,"K"),html);
  a.throws(()=>inspect(run("K"),"K\n"));a.throws(()=>inspect(run("K")," K"));
});
test("no active HTML is emitted and Unicode lookup input retains case",async()=>{
  const value=await convert(run("Krishna","ScaGoudy","background-image:url(https://not-fetched.invalid)"),"Krishna","word",s=>{
    a.equal(s,"Krishna");return ["Kṛṣṇa"];
  });
  a.equal(value.text,"Kåñëa");a.ok(!value.html.includes("url("));
  const out=await convert(run("Test","Aptos"),"Test","word",()=>['A<b>&"']);
  a.ok(out.html.includes("A&lt;b&gt;&amp;&quot;"));
  await a.rejects(convert(run("SP"),"SP","letter"),/exactly one letter/);
  await a.rejects(convert(run("x"),"x","letter"),/no conversion/);
});
test("CLI reports only a verified change and refuses malformed or unproven origins",()=>{
  const exe=path.join(__dirname,"clipboard.js");
  function cli(input) {return spawnSync(process.execPath,[exe,"word"],{input:JSON.stringify(input),encoding:"utf8"});}
  const pass=cli({html:run("K")+eop(),plain:"K "});
  a.equal(pass.status,0,JSON.stringify(pass)); a.equal(JSON.parse(pass.stdout).text,"Kåñëa ");
  const fail=cli({html:'<span style="font-family:Aptos">K</span>',plain:"K"});
  a.notEqual(fail.status,0);a.equal(fail.stdout,""); a.match(fail.stderr,/Word document/);
});

test("the tray can override the encoding of a verified Word selection", async()=>{
  for (const [font,preference,want] of [["Aptos","balaram","Kåñëa"],["ScaGoudy","unicode","Kṛṣṇa"],["ScaGoudy","plain","Krsna"]]) {
    const out=await api.convert({html:run("K",font),plain:"K",kind:"word",preference},stub);
    a.equal(out.text,want); a.equal(out.mode,preference);
  }
});
