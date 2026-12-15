// Offline behavior test on our UI code. A minimal DOM double cannot validate browser layout.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {runInNewContext} from 'node:vm';

class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.options = [];
    this.attrs = {};
    this.style = {};
    this.value = '';
    this.clientWidth = 800;
    this.clientHeight = 180;
  }
  setAttribute(k,v){ this.attrs[k]=v; }
  append(...nodes){ this.children.push(...nodes); }
  replaceChildren(...nodes){ this.children=nodes; }
  add(option){ this.options.push(option); }
  getBoundingClientRect(){return {top:0,bottom:20};}
}
function load(template,file) {
  const source = readFileSync(file,'utf8');
  const data = source.match(/<script id="journal" type="application\/json">([^<]+)<\/script>/)[1];
  const expected = readFileSync(template,'utf8')
    .replace('__OUTCOME__','Finished').replace('__JOURNAL__',()=>data);
  assert.equal(source,expected);
  const scripts = source.match(/<script>\s*([\s\S]*?)<\/script>/)[1];
  const nodes = new Map([...source.matchAll(/<([a-z]+)[^>]* id="([^"]+)"/g)].map(x=>[x[2],new Element(x[1])]));
  const el = id=>nodes.get(id);
  el('journal').textContent = data;
  let keydown;
  const document = {
    createElement:tag=>new Element(tag),
    createElementNS:(_,tag)=>new Element(tag),
    getElementById:el,
    addEventListener:(type,fn)=>{if(type==='keydown')keydown=fn;}
  };
  runInNewContext(scripts, {document,Option:class {},ResizeObserver:class {observe(){}}});
  return {el,step:key=>keydown({key,target:el('list'),preventDefault(){}}),events:JSON.parse(data)};
}
test('follow a receipt and navigate filtered events without contacting a provider',()=>{
  const {el,events,step}=load('src/freerun/inspector.html',process.argv[2]||'examples/inspection.html');
  assert.equal(el('list').children.length,events.length);
  assert.match(el('summary').textContent,/Finished$/);
  assert.equal(el('title').textContent,'Artifact reused');
  assert.equal(el('left').textContent,30-events.slice(0,events.findIndex(e=>e.kind==='reuse')+1).reduce((a,e)=>a+e.cost,0));
  el('links').children[0].onclick();
  assert.equal(el('title').textContent,'Artifact verified');
  step('ArrowRight');
  assert.equal(el('title').textContent,'Tool dispatched');
  el('category').value='effect';
  el('category').onchange();
  assert.equal(el('list').children.length,5);
  assert.equal(el('title').textContent,'Dispatch recorded');
  step('ArrowRight');step('ArrowRight');
  assert.equal(el('title').textContent,'Duplicate suppressed');
  el('branch').value='batch';
  el('branch').onchange();
  assert.equal(el('detail').hidden,true);
  el('category').value='reject';
  el('category').onchange();
  assert.equal(el('detail').hidden,false);
  assert.equal(el('list').children.length,2);
  el('next').onclick();
  assert.equal(el('title').textContent,'Branch failed');
  assert.equal(el('next').disabled,true);
  el('prev').onclick();
  assert.equal(el('title').textContent,'Request rejected');
  el('branch').value='';el('category').value='';el('category').onchange();
  el('list').children.at(-1).onclick();
  assert.equal(JSON.parse(el('value').textContent).outputs.total,18);
  assert.equal(el('left').textContent,0);
});
