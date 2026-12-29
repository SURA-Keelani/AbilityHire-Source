'use strict';
const fs=require('node:fs/promises');
const path=require('node:path');
const os=require('node:os');
const {createRequire}=require('node:module');
const {classify,allowedUrl,parsePort,WCAG_TAGS,measureTarget,contrastEvidence}=require('./accessibility_audit.cjs');
const PAGES={
  seeker:['/seekerdashboard','/my-applications','/favorites','/profile','/editprofile','/notifications','/setting'],
  publisher:['/publisherdashboard','/postjobs','/edit_job/1','/applicants','/publisherprofile','/editpublisherprofile','/notifications','/setting'],
  admin:['/admin/']
};
function validBundle(bundle,marker,port,now=Math.floor(Date.now()/1000)) {
  return bundle?.run===marker.run && bundle?.port===port && bundle.expires>now &&
    bundle.cookie==='abilityhire_auth_qa' &&
    Object.keys(PAGES).every(role=>typeof bundle.values?.[role]==='string'&&bundle.values[role].length>0);
}
async function checkKeyboardSkip(page) {
  // Test actual first-Tab behavior on the fresh document, before axe can
  // inspect/manipulate focus. Never programmatically focus the skip link.
  await page.bringToFront();
  const focused=await page.waitForFunction(()=>document.hasFocus(),null,{timeout:3000})
    .then(()=>true,()=>false);
  const state=()=>page.evaluate(()=>({
    tag:document.activeElement?.tagName||'none',
    id:document.activeElement?.id||'',
    skip:!!document.activeElement?.classList.contains('skip-link'),
    main:document.activeElement?.id==='main',
    documentFocused:document.hasFocus()
  }));
  const before=await state();
  if(!focused||!['BODY','HTML'].includes(before.tag))
    return {ok:false,phase:'initial-focus',state:before};
  await page.keyboard.press('Tab');
  const skip=await page.waitForFunction(()=>document.activeElement?.classList.contains('skip-link'),null,{timeout:2000})
    .then(()=>true,()=>false);
  if(!skip)return {ok:false,phase:'first-tab',state:await state()};
  // Do not press Enter on an unexpected element.
  await page.keyboard.press('Enter');
  const main=await page.waitForFunction(()=>document.activeElement?.id==='main',null,{timeout:2000})
    .then(()=>true,()=>false);
  return {ok:main,phase:'enter',state:await state()};
}

async function main() {
  const port=parsePort(process.argv[2]||5007);
  const manual=process.argv.includes('--manual');
  const origin='http://127.0.0.1:'+port;
  const toolsDir=process.env.ABILITYHIRE_A11Y_DIR||path.join(process.env.LOCALAPPDATA||os.homedir(),'AbilityHire-A11y');
  const localRequire=createRequire(path.join(toolsDir,'package.json'));
  const {chromium}=localRequire('playwright');
  const axe=localRequire('axe-core');
  const response=await fetch(origin+'/__qa_authenticated_accessibility',{redirect:'error',signal:AbortSignal.timeout(5000)});
  const marker=await response.json();
  if(!response.ok||marker.status!=='qa-auth-accessibility-v1'||marker.schema!=='abilityhireqa'||!/^[a-f0-9]{32}$/.test(marker.run))
    throw Error('Start dedicated authenticated accessibility QA server');
  const bundle=JSON.parse(await fs.readFile(path.join(toolsDir,'auth-'+marker.run+'.json'),'utf8'));
  if(!validBundle(bundle,marker,port)) throw Error('QA session bundle expired or mismatched');
  const browser=await chromium.launch({channel:'chrome',headless:!manual});
  const counts={PASS:0,REVIEW:0,FAIL:0};
  const record=(status,label)=>{counts[status]++;console.log(status.padEnd(6)+' | '+label);};
  const contexts=[];
  let pageErrors=0, blocked=0;
  const wide={width:1280,height:900}, narrow={width:320,height:800};
  try {
    console.log('QA-only authenticated sessions; axe '+axe.version+'; all browser POST blocked');
    if(manual)console.log('Automated phase: do not interact with Chrome until Manual mode appears.');
    for(const [role,routes] of Object.entries(PAGES)) {
      const context=await browser.newContext({viewport:wide,serviceWorkers:'block',permissions:[]});
      contexts.push(context);
      await context.addCookies([{name:bundle.cookie,value:bundle.values[role],url:origin,
        httpOnly:true,secure:false,sameSite:'Lax'}]);
      await context.route('**/*',route=>{
        if(allowedUrl(route.request().url(),origin)&&route.request().method()==='GET')return route.continue();
        blocked++;return route.abort();
      });
      const page=await context.newPage();
      page.on('pageerror',()=>pageErrors++);
      const open=async(route,lang,viewport)=>{
        await page.setViewportSize(viewport);
        const expected=route+'?lang='+lang;
        const res=await page.goto(origin+expected,{waitUntil:'load',timeout:20000});
        if(!res||res.status()!==200||page.url()!==origin+expected)throw Error('Unexpected page/redirect: '+role+' '+route);
        await page.locator('main#main').waitFor({timeout:5000});
      };
      for(const lang of ['en','ar']) {
        for(const route of routes) {
          const label=role+' '+lang+' '+route;
          try {
            await open(route,lang,wide);
            const structure=await page.evaluate(lang=>({valid:document.documentElement.lang===lang&&
              document.documentElement.dir===(lang==='ar'?'rtl':'ltr')&&document.querySelectorAll('main').length===1&&
              document.querySelectorAll('main h1').length===1&&!!document.title.trim(),
              error:!!document.querySelector('main .notice-danger')}),lang);
            record(structure.valid&&!structure.error?'PASS':'FAIL',label+' landmarks/language/content');
            const keyboard=await checkKeyboardSkip(page);
            record(keyboard.ok?'PASS':'FAIL',label+' keyboard skip link/focus');
            if(!keyboard.ok)console.log('  KEYBOARD '+keyboard.phase+' | '+JSON.stringify(keyboard.state));
            // Reload so axe evaluates the same initial UI as other audits,
            // without focus-induced scrolling from the keyboard check.
            await open(route,lang,wide);
            await page.evaluate(axe.source);
            const result=await page.evaluate(tags=>window.axe.run({runOnly:{type:'tag',values:tags},resultTypes:['violations','incomplete','passes']}),WCAG_TAGS);
            record(classify(result),label+' axe violations='+result.violations.length+' manual-review='+result.incomplete.length);
            for(const group of ['violations','incomplete'])for(const rule of result[group]){
              console.log('  '+group+' '+rule.id+' ('+rule.nodes.length+' nodes) '+JSON.stringify(rule.nodes.map(n=>n.target)));
              if(group==='incomplete'&&rule.id==='color-contrast') for(const node of rule.nodes) {
                for(const sample of await measureTarget(page,node.target)) {
                  const evidence=contrastEvidence(sample);
                  console.log('  CONTRAST '+evidence.status+' | '+label+' | '+JSON.stringify(node.target)+' | '+
                    (evidence.ratio===undefined?evidence.reason:evidence.ratio.toFixed(2)+':1 (minimum '+evidence.threshold+':1)'));
                }
              }
            }
            await open(route,lang,narrow);
            const size=await page.evaluate(()=>({width:document.documentElement.clientWidth,
              scroll:Math.max(document.documentElement.scrollWidth,document.body.scrollWidth)}));
            record(size.scroll<=size.width+1?'PASS':'FAIL',label+' 320px reflow '+size.scroll+'/'+size.width);
          } catch {
            record('FAIL',label+' page or audit unavailable');
          }
        }
      }
      if(manual)await open(routes[0],'en',wide);
    }
    record(pageErrors===0?'PASS':'FAIL','unhandled browser script errors='+pageErrors);
    console.log('Blocked non-GET/external browser requests: '+blocked);
    console.log('Summary: '+counts.PASS+' PASS, '+counts.REVIEW+' REVIEW, '+counts.FAIL+' FAIL');
    console.log('QA session rendering only; no form submission, no real accounts, no conformance certification.');
    process.exitCode=counts.FAIL?1:counts.REVIEW?2:0;
    if(manual){
      console.log('Manual mode: three separate browser contexts at dashboards. All submissions blocked. Press Enter here to close.');
      await new Promise(resolve=>{process.stdin.resume();process.stdin.once('data',resolve);});
      process.stdin.pause();
    }
  } finally {
    for(const context of contexts)await context.close();
    await browser.close();
  }
}
module.exports={PAGES,validBundle,checkKeyboardSkip};
if(require.main===module)main().catch(()=>{console.error('FAIL | Could not start authenticated QA browser; verify running server, Node tools and bundle.');process.exitCode=1;});
