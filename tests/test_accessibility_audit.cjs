'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const {classify,parsePort,allowedUrl,summarize,WCAG_TAGS} = require('../accessibility_audit.cjs');

test('incomplete axe checks are never counted as pass', () => {
  assert.equal(classify({violations:[], incomplete:[]}), 'PASS');
  assert.equal(classify({violations:[], incomplete:[{}]}), 'REVIEW');
  assert.equal(classify({violations:[{}], incomplete:[{}]}), 'FAIL');
});
test('only exact local origin is permitted', () => {
  const origin='http://127.0.0.1:5006';
  assert(allowedUrl(origin+'/jobs?lang=ar',origin));
  for (const url of ['https://example.org','http://localhost:5006',
    'http://127.0.0.1:5005','http://127.0.0.1:5006@evil.invalid','file:///tmp','bad'])
    assert.equal(allowedUrl(url,origin),false);
});
test('fixed port and WCAG 2.2 A/AA tags', () => {
  assert.equal(parsePort(),5006);
  assert.throws(()=>parsePort('https://example.org'));
  assert.throws(()=>parsePort(0));
  assert(WCAG_TAGS.includes('wcag22aa'));
  assert(WCAG_TAGS.includes('wcag21aa'));
});
test('report excludes raw DOM HTML and failure text', () => {
  const result=summarize({violations:[{id:'label',impact:'critical',
    nodes:[{target:['#example'],html:'private HTML',failureSummary:'private text'}]}],
    incomplete:[],passes:[{},{}]});
  assert.equal(result.passes,2);
  assert.deepEqual(result.violations[0].targets,[['#example']]);
  assert(!JSON.stringify(result).includes('private'));
});

test('CSS contrast uses relative luminance and rejects uncertain colors', () => {
  const {contrastRatio,contrastEvidence}=require('../accessibility_audit.cjs');
  assert.equal(contrastRatio('rgb(255, 255, 255)','rgb(0, 0, 0)'),21);
  assert.equal(contrastRatio('rgb(0, 0, 0)','rgb(0, 0, 0)'),1);
  assert.equal(contrastRatio('rgba(0, 0, 0, 0.5)','rgb(255, 255, 255)'),null);
  const sample={foreground:'rgb(119, 119, 119)',background:'rgb(255, 255, 255)',fontSize:16,fontWeight:400};
  assert.equal(contrastEvidence(sample).status,'BELOW');
  assert.equal(contrastEvidence({...sample,fontSize:24}).status,'MEETS');
  assert.equal(contrastEvidence({reason:'gradient'}).status,'VISUAL');
});
