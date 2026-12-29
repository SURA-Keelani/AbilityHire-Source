'use strict';
// Capture the actual application only from the two existing loopback QA harnesses.
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const {parsePort, allowedUrl} = require('./accessibility_audit.cjs');
const {validBundle} = require('./authenticated_accessibility_audit.cjs');

const PUBLIC_MARKER = '/__qa_accessibility';
const AUTH_MARKER = '/__qa_authenticated_accessibility';
const MODES = Object.freeze({public:5006, authenticated:5007});
const WIDE = {width:1366,height:900};
const MOBILE = {width:390,height:844};

function validMarker(mode, marker) {
  if (marker?.schema !== 'abilityhireqa') return false;
  if (mode === 'public') return marker.status === 'qa-accessibility-v1';
  return mode === 'authenticated' &&
    marker.status === 'qa-auth-accessibility-v1' && /^[a-f0-9]{32}$/.test(marker.run);
}

function permittedRequest(mode, url, method, body, origin) {
  if (!Object.hasOwn(MODES,mode) || !allowedUrl(url,origin)) return false;
  if (method === 'GET') return true;
  if (mode !== 'public' || method !== 'POST' ||
      new URL(url).pathname !== '/job-matching' || typeof body !== 'string') return false;
  const params = new URLSearchParams(body);
  if ([...params.keys()].some(key=>!['mode','method','skills','form_csrf','location'].includes(key)) ||
      (params.has('location') && (params.getAll('location').length!==1 || params.get('location')!==''))) return false;
  const exact = (key,value) => params.getAll(key).length === 1 && params.get(key) === value;
  return exact('mode','demo') && exact('method','lexical') &&
    exact('skills','Python, SQL') && params.getAll('form_csrf').length === 1 &&
    Boolean(params.get('form_csrf')) && !params.has('cv');
}

function isOutside(root,candidate) {
  const relative = path.relative(root,candidate);
  return Boolean(relative && (relative === '..' ||
    relative.startsWith('..'+path.sep) || path.isAbsolute(relative)));
}

async function capture(mode, port) {
  if (!Object.hasOwn(MODES,mode)) throw Error('Invalid capture mode');
  const origin = 'http://127.0.0.1:'+port;
  const base = process.env.LOCALAPPDATA || os.homedir();
  const toolsDir = process.env.ABILITYHIRE_A11Y_DIR || path.join(base,'AbilityHire-A11y');
  const localRequire = createRequire(path.join(toolsDir,'package.json'));
  const {chromium} = localRequire('playwright');
  const response = await fetch(origin+(mode==='public'?PUBLIC_MARKER:AUTH_MARKER),
    {redirect:'error',signal:AbortSignal.timeout(5000)});
  if (!response.ok) throw Error('Dedicated QA marker unavailable');
  const marker = await response.json();
  if (!validMarker(mode,marker)) throw Error('Dedicated QA marker invalid');
  let bundle;
  if (mode==='authenticated') {
    bundle = JSON.parse(await fs.readFile(path.join(toolsDir,'auth-'+marker.run+'.json'),'utf8'));
    if (!validBundle(bundle,marker,port)) throw Error('Expired or mismatched QA sessions');
  }
  const repo = await fs.realpath(__dirname);
  const outputRoot = path.resolve(base,'AbilityHire-Showcase');
  if (!isOutside(repo,outputRoot)) throw Error('Output must be outside repository');
  await fs.mkdir(outputRoot,{recursive:true});
  const realRoot = await fs.realpath(outputRoot);
  if (!isOutside(repo,realRoot)) throw Error('Output symlink points inside repository');
  const output = await fs.mkdtemp(path.join(realRoot,mode+'-'));
  const browser = await chromium.launch({channel:'chrome',headless:true});
  let blocked=0, pageErrors=0;
  const contexts=[];
  const images=[];
  async function contextFor(role) {
    const context = await browser.newContext({viewport:WIDE,serviceWorkers:'block',
      permissions:[],deviceScaleFactor:1,reducedMotion:'reduce'});
    contexts.push(context);
    await context.route('**/*',route => {
      const req = route.request();
      if (permittedRequest(mode,req.url(),req.method(),req.postData(),origin))
        return route.continue();
      blocked++;
      return route.abort();
    });
    if (role) await context.addCookies([{name:bundle.cookie,value:bundle.values[role],
      url:origin,httpOnly:true,secure:false,sameSite:'Lax'}]);
    return context;
  }
  async function open(page,route,lang='en',viewport=WIDE) {
    await page.setViewportSize(viewport);
    const target = origin+route+'?lang='+lang;
    const res = await page.goto(target,{waitUntil:'load',timeout:20000});
    if (!res || res.status()!==200 || page.url()!==target) throw Error('Unexpected page response');
    await page.locator('main#main').waitFor({timeout:5000});
    if (await page.locator('html').getAttribute('lang')!==lang ||
        await page.locator('html').getAttribute('dir')!==(lang==='ar'?'rtl':'ltr'))
      throw Error('Unexpected locale');
  }
  async function shot(page,name,caption,{fullPage=false}={}) {
    // Screenshots contain page pixels only; never browser chrome, terminal or cookies.
    if (!allowedUrl(page.url(),origin) || await page.locator('main .notice-danger').count())
      throw Error('Unexpected page');
    // Refuse readable email addresses outside the known synthetic domain.
    const emails = await page.locator('body').innerText();
    const found = emails.match(/[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}/gi)||[];
    if (found.some(email=>!email.toLowerCase().endsWith('@example.invalid')))
      throw Error('Unexpected email on page');
    await page.evaluate(()=>document.fonts.ready);
    const bytes = await page.screenshot({animations:'disabled',fullPage,caret:'hide'});
    const filename = name+'.png';
    await fs.writeFile(path.join(output,filename),bytes,{flag:'wx'});
    images.push({filename,caption,sha256:crypto.createHash('sha256').update(bytes).digest('hex')});
    console.log('PASS | '+filename);
  }
  try {
    if (mode==='public') {
      const context = await contextFor();
      const page = await context.newPage();
      page.on('pageerror',()=>pageErrors++);
      await open(page,'/');
      await shot(page,'01-home-en','English public landing page');
      await open(page,'/','ar');
      await shot(page,'02-home-ar','Arabic public landing page');
      await open(page,'/','en',MOBILE);
      await shot(page,'03-home-mobile','Mobile viewport, English landing page');
      await open(page,'/jobs');
      await shot(page,'04-job-board','Synthetic public jobs');
      await page.locator('#accessibility-tools > summary').click();
      await page.locator('#access-contrast').waitFor({timeout:5000});
      await shot(page,'05-accessibility-settings','Accessibility controls open');
      await open(page,'/job-matching');
      await page.locator('#skills').fill('Python, SQL');
      await page.locator('input[name="mode"][value="demo"]').check();
      await page.locator('select[name="method"]').selectOption('lexical');
      const [nav] = await Promise.all([
        page.waitForNavigation({waitUntil:'load',timeout:20000}),
        page.locator('form.matching-form button[type="submit"]').click()
      ]);
      if (!nav || nav.status()!==200) throw Error('Fictional matching did not respond');
      await page.locator('.results-header').waitFor({timeout:10000});
      const resultLabel=await page.locator('.results-header').innerText();
      if (!resultLabel.includes('Keyword matching') || !resultLabel.includes('Fictional examples') ||
          !await page.locator('.match-card').count()) throw Error('Unexpected matching result');
      await shot(page,'06-keyword-results','Fictional keyword matching results',{fullPage:true});
      await open(page,'/accessibility_map');
      await shot(page,'07-map-list','Public city-level accessibility list (external map not loaded)');
    } else {
      for (const [role,route,name,caption] of [
        ['seeker','/seekerdashboard','08-seeker-dashboard','Fictional seeker dashboard'],
        ['publisher','/publisherdashboard','09-employer-dashboard','Fictional employer dashboard'],
        ['admin','/admin/','10-admin-dashboard','Temporary QA administrator dashboard']
      ]) {
        const context = await contextFor(role);
        const page = await context.newPage();
        page.on('pageerror',()=>pageErrors++);
        await open(page,route);
        await shot(page,name,caption);
      }
    }
    const expected=mode==='public'?7:3;
    if (images.length!==expected || pageErrors) throw Error('Incomplete capture or browser errors');
    await fs.writeFile(path.join(output,'manifest.json'),JSON.stringify({
      mode,scope:'Actual local synthetic QA rendering; review every image before sharing',
      count:images.length,blockedRequests:blocked,images
    },null,2),{flag:'wx'});
    console.log('Summary: '+images.length+' PNG captures, 0 FAIL');
    console.log('Saved outside repository: '+output);
    console.log('Review each image before sharing; no automatic publishing.');
  } finally {
    for (const context of contexts) await context.close();
    await browser.close();
  }
}

module.exports={validMarker,permittedRequest,isOutside};
if(require.main===module) {
  const mode=process.argv[2];
  Promise.resolve().then(()=>capture(mode,parsePort(process.argv[3]||MODES[mode])))
    .catch(()=>{console.error('FAIL | Capture incomplete. Check QA server, synthetic fixtures, Chrome, Node tools and privacy review; do not publish partial captures.');process.exitCode=1;});
}
