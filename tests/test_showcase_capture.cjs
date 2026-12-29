'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const path=require('node:path');
const {validMarker,permittedRequest,isOutside}=require('../showcase_capture.cjs');
const origin='http://127.0.0.1:5006';
test('only dedicated synthetic marker accepted',()=>{
  assert(validMarker('public',{schema:'abilityhireqa',status:'qa-accessibility-v1'}));
  assert(!validMarker('public',{schema:'abilityhire',status:'qa-accessibility-v1'}));
  assert(validMarker('authenticated',{schema:'abilityhireqa',status:'qa-auth-accessibility-v1',run:'a'.repeat(32)}));
  assert(!validMarker('authenticated',{schema:'abilityhireqa',status:'qa-auth-accessibility-v1',run:'../unsafe'}));
  assert(!validMarker('other',{schema:'abilityhireqa',status:'qa-accessibility-v1'}));
});
test('only local GET and one scoped fictional matching POST allowed',()=>{
  const url=origin+'/job-matching';
  const data='mode=demo&method=lexical&skills=Python%2C+SQL&form_csrf=synthetic';
  assert(permittedRequest('public',url,'GET',null,origin));
  assert(permittedRequest('public',url,'POST',data,origin));
  assert(permittedRequest('public',url,'POST',data+'&location=',origin));
  for(const [mode,target,method,body] of [
    ['authenticated',url,'POST',data],['public',origin+'/login','POST',data],
    ['public','https://example.invalid/','GET',null],['public',url,'POST',data+'&mode=live'],
    ['public',url,'POST',data.replace('demo','live')],['public',url,'POST',data.replace('lexical','semantic')],
    ['public',url,'POST',data.replace('Python','Private')],['public',url,'POST',data+'&cv=anything'],
    ['public',url,'POST',data+'&location=Private'],['public',url,'POST',data+'&extra=x'],
    ['public',url,'POST',data.replace('synthetic','')],['public',url,'DELETE',null]
  ]) assert(!permittedRequest(mode,target,method,body,origin));
});
test('output path must be outside the checkout',()=>{
  const root=path.resolve('checkout');
  assert(!isOutside(root,root));
  assert(!isOutside(root,path.join(root,'images')));
  assert(isOutside(root,path.resolve('other','images')));
});
