/* Local Chromium/axe audit. No accounts, no external networking, no uploads.
   npm tools stay outside the project and are never shipped with Flask. */
'use strict';
const path = require('node:path');
const {createRequire} = require('node:module');
const os = require('node:os');

const WCAG_TAGS = ['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22a','wcag22aa'];
const MARKER = {status:'qa-accessibility-v1',schema:'abilityhireqa'};
const PAGES = [
  ['Home','/'], ['Jobs','/jobs'], ['Matching','/job-matching'],
  ['Map list','/accessibility_map'], ['Employers','/employers'], ['About','/about'],
  ['Sign in','/login'], ['Sign up','/signup'], ['Password recovery','/forget_password'],
  ['Admin sign in','/admin/login']
];
const WIDE = {width:1280,height:900};
const NARROW = {width:320,height:800};

function classify(result) {
  if (result.violations.length) return 'FAIL';
  return result.incomplete.length ? 'REVIEW' : 'PASS';
}

function parsePort(value) {
  const port = value === undefined ? 5006 : Number(value);
  if (!Number.isInteger(port) || port < 1024 || port > 65535) throw Error('Invalid local port');
  return port;
}

function allowedUrl(url, origin) {
  try { return new URL(url).origin === origin; }
  catch { return false; }
}

function summarize(result) {
  // Only rule IDs and DOM selectors; never dump HTML/text or cookies.
  const clean = entry => ({
    id:entry.id, impact:entry.impact || 'unknown',
    nodes:entry.nodes.length,
    targets:entry.nodes.slice(0,3).map(node => node.target)
  });
  return {violations:result.violations.map(clean), incomplete:result.incomplete.map(clean),
    passes:result.passes.length};
}

// Conservative supplemental evidence for flat, opaque CSS colors. This is not
// a rendered-pixel or overlapping-element analysis and cannot override axe.
function parseColor(value) {
  const match = /^rgba?\(\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*(?:,\s*(\d+(?:\.\d+)?))?\s*\)$/.exec(value);
  if (!match) return null;
  const rgb = match.slice(1,4).map(Number);
  const alpha = match[4] === undefined ? 1 : Number(match[4]);
  return rgb.every(x=>x>=0&&x<=255)&&alpha>=0&&alpha<=1 ? {rgb,alpha} : null;
}

function contrastRatio(foreground,background) {
  const fg=parseColor(foreground), bg=parseColor(background);
  if (!fg || !bg || fg.alpha!==1 || bg.alpha!==1) return null;
  const luminance=rgb=>rgb.map(n=>n/255).map(x=>x<=0.04045?x/12.92:((x+0.055)/1.055)**2.4)
    .reduce((sum,x,i)=>sum+x*[0.2126,0.7152,0.0722][i],0);
  const a=luminance(fg.rgb),b=luminance(bg.rgb);
  return (Math.max(a,b)+0.05)/(Math.min(a,b)+0.05);
}

function contrastEvidence(sample) {
  if (!sample || sample.reason) return {status:'VISUAL',reason:sample?.reason || 'unresolved target'};
  const ratio=contrastRatio(sample.foreground,sample.background);
  if (ratio===null) return {status:'VISUAL',reason:'non-opaque or unsupported CSS color'};
  const large=sample.fontSize>=24 || (sample.fontSize>=18.6667 && sample.fontWeight>=700);
  const threshold=large?3:4.5;
  return {status:ratio>=threshold?'MEETS':'BELOW',ratio,threshold};
}

async function measureTarget(page,target) {
  if (!Array.isArray(target)||target.length!==1||typeof target[0]!=='string')
    return [{reason:'nested target requires visual inspection'}];
  return page.evaluate(selector=>{
    let nodes;
    try {nodes=document.querySelectorAll(selector);} catch {return [{reason:'unsupported selector'}];}
    if(nodes.length!==1) return [{reason:'selector not unique'}];
    const el=nodes[0], style=getComputedStyle(el);
    let background=null;
    const transparent=c=>c==='transparent'||/^rgba\([^)]*,\s*0(?:\.0+)?\s*\)$/.test(c);
    for(let current=el;current;current=current.parentElement) {
      const cs=getComputedStyle(current);
      if(cs.opacity!=='1'||cs.filter!=='none'||cs.mixBlendMode!=='normal'||(cs.backdropFilter&&cs.backdropFilter!=='none'))
        return [{reason:'composited or filtered element'}];
      if(background===null) {
        if(cs.backgroundImage!=='none') return [{reason:'image/gradient background'}];
        if(!transparent(cs.backgroundColor)) background=cs.backgroundColor;
      }
    }
    if(!background) return [{reason:'no explicit background'}];
    const samples=[{kind:'element',foreground:style.color,background,
      fontSize:parseFloat(style.fontSize),fontWeight:parseFloat(style.fontWeight)}];
    if((el instanceof HTMLTextAreaElement||el instanceof HTMLInputElement)&&el.matches(':placeholder-shown')) {
      const ps=getComputedStyle(el,'::placeholder');
      samples.push(ps.opacity!=='1'?{kind:'placeholder',reason:'placeholder opacity'}:
        {kind:'placeholder',foreground:ps.color,background,fontSize:parseFloat(ps.fontSize),fontWeight:parseFloat(ps.fontWeight)});
    }
    return samples;
  },target[0]);
}

async function main() {
  const port = parsePort(process.argv[2]);
  const origin = 'http://127.0.0.1:' + port;
  const toolsDir = process.env.ABILITYHIRE_A11Y_DIR || path.join(process.env.LOCALAPPDATA || os.homedir(),'AbilityHire-A11y');
  const localRequire = createRequire(path.join(toolsDir,'package.json'));
  const {chromium} = localRequire('playwright');
  const axe = localRequire('axe-core');
  const initial = await fetch(origin + '/__qa_accessibility', {redirect:'error',signal:AbortSignal.timeout(5000)});
  const marker = await initial.json();
  if (initial.status !== 200 || marker.status !== MARKER.status || marker.schema !== MARKER.schema) {
    throw Error('Start the dedicated accessibility QA server; ordinary servers are not accepted');
  }
  console.log('PASS | Dedicated QA accessibility server identified');
  console.log('axe-core version: ' + axe.version + ' | WCAG A/AA tags through 2.2');
  const browser = await chromium.launch({channel:'chrome',headless:true});
  const stages = [];
  let blockedExternal = 0;
  let pageErrors = 0;
  const record = (status,label) => {
    stages.push(status); console.log(status.padEnd(6)+' | '+label);
  };
  try {
    const context = await browser.newContext({viewport:WIDE,locale:'en-US',serviceWorkers:'block',permissions:[]});
    await context.route('**/*',route => {
      if (allowedUrl(route.request().url(),origin)) return route.continue();
      blockedExternal += 1;
      return route.abort();
    });
    const page = await context.newPage();
    page.on('pageerror', () => {pageErrors += 1;});
    async function open(route, lang, viewport=WIDE) {
      await page.setViewportSize(viewport);
      const response = await page.goto(origin+route+'?lang='+lang,{waitUntil:'load',timeout:15000});
      if (!response || response.status() !== 200 || !allowedUrl(page.url(),origin))
        throw Error('Page unavailable: '+route);
      await page.locator('main#main').waitFor({timeout:5000});
    }
    async function axeScan(label) {
      // DevTools evaluation loads the locally installed axe script, without
      // weakening the application's CSP or downloading remote code.
      await page.evaluate(axe.source);
      const result = await page.evaluate(tags => window.axe.run({
        runOnly:{type:'tag',values:tags},resultTypes:['violations','incomplete','passes']
      }), WCAG_TAGS);
      const outcome = classify(result);
      const summary = summarize(result);
      record(outcome,label+' | axe violations='+summary.violations.length+
             ' manual-review='+summary.incomplete.length+' passed rules='+summary.passes);
      for (const rule of result.incomplete.filter(item=>item.id==='color-contrast')) {
        for (const node of rule.nodes) {
          for (const sample of await measureTarget(page,node.target)) {
            const evidence=contrastEvidence(sample);
            const detail=evidence.ratio===undefined?evidence.reason:
              evidence.ratio.toFixed(2)+':1 (minimum '+evidence.threshold+':1; '+sample.foreground+' on '+sample.background+')';
            console.log('  CONTRAST '+evidence.status+' | '+label+' | '+JSON.stringify(node.target)+
              ' '+(sample.kind||'element')+' | '+detail);
          }
        }
      }
      for (const group of ['violations','incomplete']) {
        for (const item of summary[group]) {
          console.log('  '+group+' '+item.id+' ('+item.impact+', '+item.nodes+' node(s)) '+JSON.stringify(item.targets));
        }
      }
    }
    async function structure(lang,label) {
      const data = await page.evaluate(() => ({
        lang:document.documentElement.lang,dir:document.documentElement.dir,
        mains:document.querySelectorAll('main').length,
        h1:document.querySelectorAll('main h1').length,title:!!document.title.trim(),
        css:getComputedStyle(document.body).fontFamily,
        ready:document.documentElement.dataset.text!==undefined
      }));
      const ok = data.lang===lang && data.dir===(lang==='ar'?'rtl':'ltr') &&
        data.mains===1 && data.h1===1 && data.title && data.ready;
      if (!ok) record('FAIL',label+' language/landmarks/title/shared JS');
      return ok;
    }
    async function reflow(label) {
      const size = await page.evaluate(() => ({
        width:document.documentElement.clientWidth,
        scroll:Math.max(document.documentElement.scrollWidth,document.body.scrollWidth)
      }));
      record(size.scroll<=size.width+1?'PASS':'FAIL',label+' | viewport='+size.width+' scrollWidth='+size.scroll);
    }
    async function settings(lang) {
      await open('/job-matching',lang);
      // First Tab should expose the skip link; Enter focuses main.
      await page.keyboard.press('Tab');
      const skip = await page.evaluate(()=>document.activeElement.classList.contains('skip-link'));
      await page.keyboard.press('Enter');
      const main = await page.evaluate(()=>document.activeElement.id==='main');
      record(skip&&main?'PASS':'FAIL',lang+' keyboard skip link and focus');
      const summary = page.locator('#accessibility-tools > summary');
      await summary.focus();
      await page.keyboard.press('Enter');
      const opened = await page.locator('#accessibility-tools').evaluate(e=>e.open);
      await page.keyboard.press('Tab');
      await page.keyboard.press('Escape');
      const closed = await page.locator('#accessibility-tools').evaluate(e=>!e.open);
      const restored = await summary.evaluate(e=>document.activeElement===e);
      record(opened&&closed&&restored?'PASS':'FAIL',lang+' panel keyboard open/Escape/focus return');
      await summary.click();
      await page.locator('#access-contrast').check();
      await page.locator('#access-spacing').check();
      await page.locator('#access-links').check();
      await page.locator('#access-motion').check();
      await axeScan(lang+' high contrast + settings open');
      await page.locator('input[name="ah-text-size"][value="200"]').check();
      await page.locator('#access-close').click();
      const preferences = await page.evaluate(() => {
        const r=document.documentElement;
        const css=getComputedStyle(document.body);
        const font=parseFloat(css.fontSize);
        return r.dataset.text==='200' && r.dataset.contrast==='high' &&
          r.dataset.spacing==='on' && r.dataset.links==='on' && r.dataset.motion==='on' &&
          parseFloat(getComputedStyle(r).fontSize)>=32 &&
          parseFloat(css.letterSpacing)>=font*.12-.01 &&
          parseFloat(css.wordSpacing)>=font*.16-.01;
      });
      record(preferences?'PASS':'FAIL',lang+' preferences and 200% text applied');
      await reflow(lang+' wide 200% text and spacing');
      await open('/jobs',lang);
      const persisted = await page.evaluate(()=>document.documentElement.dataset.text==='200' &&
        document.documentElement.dataset.contrast==='high');
      record(persisted?'PASS':'FAIL',lang+' preference persistence across pages');
      await page.locator('#accessibility-tools > summary').click();
      await page.locator('#access-reset').click();
      await page.locator('#access-close').click();
      const reset = await page.evaluate(()=>document.documentElement.dataset.text==='normal' &&
        document.documentElement.dataset.contrast==='normal' &&
        document.documentElement.dataset.spacing==='off');
      record(reset?'PASS':'FAIL',lang+' reset restores defaults');
    }
    for (const lang of ['en','ar']) {
      for (const [name,route] of PAGES) {
        await open(route,lang);
        await structure(lang,lang+' '+name);
        await axeScan(lang+' '+name);
        await open(route,lang,NARROW);
        await reflow(lang+' '+name+' 320px reflow');
      }
      await settings(lang);
      await open('/job-matching',lang);
      await page.locator('#skills').fill('Python, SQL');
      await page.locator('input[name="mode"][value="demo"]').check();
      await page.locator('select[name="method"]').selectOption('lexical');
      await Promise.all([
        page.waitForNavigation({waitUntil:'load',timeout:15000}),
        page.locator('form.matching-form button[type="submit"]').click()
      ]);
      await page.locator('.results-header').waitFor({timeout:10000});
      await axeScan(lang+' matching results (fictional)');
    }
    record(pageErrors===0?'PASS':'FAIL','unhandled page script errors='+pageErrors);
    console.log('External browser requests blocked: '+blockedExternal);
    const counts = Object.fromEntries(['PASS','REVIEW','FAIL'].map(key=>[key,stages.filter(s=>s===key).length]));
    console.log('Summary: '+counts.PASS+' PASS, '+counts.REVIEW+' REVIEW, '+counts.FAIL+' FAIL');
    console.log('Automated public-page checks only; not WCAG conformance certification. Authenticated flows, real screen readers and external map require manual review.');
    process.exitCode = counts.FAIL ? 1 : counts.REVIEW ? 2 : 0;
    await context.close();
  } finally { await browser.close(); }
}

module.exports = {classify, parsePort, allowedUrl, summarize, WCAG_TAGS, contrastRatio, contrastEvidence, measureTarget};
if (require.main === module) main().catch(error=>{
  console.error('FAIL | '+error.message);
  process.exitCode=1;
});
