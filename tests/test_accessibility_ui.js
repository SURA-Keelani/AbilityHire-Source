// Dependency-free browser preference/controller tests. Run: node --test tests/test_accessibility_ui.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../website/static/js/abilityhire.js'), 'utf8');
function setup(storage = new Map(), lang = 'en', blocked = false) {
  let focused;
  const element = (options = {}) => ({
    checked: false, hidden: true, open: true, textContent: '', dataset: {},
    events: {}, addEventListener(name, cb) { this.events[name] = cb; },
    fire(name, event = {}) { this.events[name]?.({ target: this, preventDefault() {}, ...event }); },
    focus() { focused = this; }, scrollIntoView() {},
    ...options
  });
  const root = { lang, dataset: {} };
  const summary = element(), skip = element();
  const elements = Object.fromEntries(['accessibility-tools','access-contrast','access-spacing','access-links','access-motion','access-reset','access-close','access-main','access-status','main','voice-nav','voice-status','voice-unsupported'].map(id => [id, element()]));
  const panel = elements['accessibility-tools'];
  panel.querySelector = () => summary;
  panel.contains = target => target === summary;
  const radios = ['normal','125','150','200'].map(value => element({value}));
  const document = {
    documentElement: root,
    getElementById: id => elements[id] || null,
    querySelectorAll: () => radios,
    querySelector: () => skip
  };
  const localStorage = {
    getItem: key => { if (blocked) throw Error('blocked'); return storage.get(key); },
    setItem: (key, value) => { if (blocked) throw Error('blocked'); storage.set(key,value); }
  };
  vm.runInNewContext(source, {document, localStorage, window:{}});
  return { root, elements, radios, panel, summary, skip, focused: () => focused };
}
test('legacy size migration and persistent controls', () => {
  const data = new Map([['ah-text','large'],['ah-contrast','high']]);
  const first = setup(data);
  assert.equal(first.root.dataset.text,'125');
  assert.equal(first.elements['access-contrast'].checked,true);
  first.radios[3].checked=true; first.radios[3].fire('change');
  for (const key of ['spacing','links','motion']) {
    first.elements['access-'+key].checked=true;
    first.elements['access-'+key].fire('change');
  }
  const second = setup(data);
  assert.equal(second.root.dataset.text,'200');
  assert.equal(second.radios[3].checked,true);
  for (const key of ['spacing','links','motion']) assert.equal(second.root.dataset[key],'on');
  second.elements['access-reset'].fire('click');
  assert.equal(second.root.dataset.text,'normal');
  assert.equal(second.root.dataset.contrast,'normal');
  assert.equal(data.get('ah-motion'),'off');
});
test('keyboard close and skip focus', () => {
  const ui = setup();
  ui.panel.fire('keydown',{key:'Escape'});
  assert.equal(ui.panel.open,false); assert.equal(ui.focused(),ui.summary);
  ui.panel.open=true;
  ui.skip.fire('click');
  assert.equal(ui.panel.open,false); assert.equal(ui.focused(),ui.elements.main);
  ui.panel.open=true;
  ui.elements['access-main'].fire('click');
  assert.equal(ui.focused(),ui.elements.main);
  ui.panel.open=true;
  ui.panel.fire('focusout',{relatedTarget:ui.elements.main});
  assert.equal(ui.panel.open,false);
});
test('blocked storage, invalid preference and unsupported speech', () => {
  const ui=setup(new Map([['ah-text','invalid']]),'ar',true);
  assert.equal(ui.root.dataset.text,'normal');
  ui.elements['access-contrast'].checked=true;
  ui.elements['access-contrast'].fire('change');
  assert.equal(ui.root.dataset.contrast,'high');
  assert.match(ui.elements['access-status'].textContent,/تحديث/);
  assert.equal(ui.elements['voice-unsupported'].hidden,false);
  assert.equal(ui.elements['voice-nav'].hidden,true);
});
