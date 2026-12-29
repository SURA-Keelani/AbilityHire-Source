'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {PAGES,validBundle}=require('../authenticated_accessibility_audit.cjs');
test('sixteen authenticated route-role combinations',()=>{
  assert.equal(Object.values(PAGES).flat().length,16);
  assert.deepEqual(PAGES.admin,['/admin/']);
});
test('reject stale, incorrect run, wrong port, missing role bundle',()=>{
 const marker={run:'example'};
 const good={run:'example',port:5007,expires:200,cookie:'abilityhire_auth_qa',values:{seeker:'a',publisher:'b',admin:'c'}};
 assert(validBundle(good,marker,5007,100));
 assert(!validBundle(good,marker,5007,200));
 assert(!validBundle(good,{run:'other'},5007,100));
 assert(!validBundle(good,marker,5008,100));
 assert(!validBundle({...good,values:{seeker:'a'}},marker,5007,100));
});

test('keyboard failure does not press Enter on the wrong element',async()=>{
 const {checkKeyboardSkip}=require('../authenticated_accessibility_audit.cjs');
 const keys=[];
 let waits=0;
 const page={
   bringToFront:async()=>{},
   waitForFunction:async()=>{if(++waits>1)throw Error('focus did not reach skip link');},
   evaluate:async()=>({tag:keys.length?'A':'BODY',id:'',skip:false,main:false,documentFocused:true}),
   keyboard:{press:async key=>keys.push(key)}
 };
 const result=await checkKeyboardSkip(page);
 assert.equal(result.ok,false);
 assert.equal(result.phase,'first-tab');
 assert.deepEqual(keys,['Tab']);
});
