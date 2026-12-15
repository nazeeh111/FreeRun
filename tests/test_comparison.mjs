// Validate the offline viewer against the released measurements. No network or DOM library.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {runInNewContext} from 'node:vm';

const html = readFileSync('results/compare.html','utf8');
const recorded = JSON.parse(readFileSync('results/spending.json','utf8'));

function openReport(width) {
  const elements = new Map();
  for (const [, id] of html.matchAll(/\bid="([^"]+)"/g)) {
    assert.ok(!elements.has(id),id);
    elements.set(id, {clientWidth:width,setAttribute(k,v){ this[k]=v; }});
  }
  function el(id) {
    assert.ok(elements.has(id),'Missing element '+id);
    return elements.get(id);
  }
  el('measurements').textContent = html.match(/id="measurements">([^<]+)</)[1];
  el('other').value='repeated';
  const src = html.match(/<script>\n([^]*?)<\/script>/)[1];
  runInNewContext(src, {document:{getElementById:el},window:{addEventListener() {}}});
  return el;
}

test('the projected rates use the exact published cap endpoints and intervals',()=>{
  const el=openReport(680);
  const data=JSON.parse(el('measurements').textContent);
  assert.equal(data.target,recorded.target_units);
  const lines=readFileSync('results/contrasts.csv','utf8').trim().split('\n');
  const fields=lines.shift().split(',');
  const contrasts=lines.map(line=>{
    const cells=line.split(',');
    return Object.fromEntries(fields.map((k,i)=>[k,cells[i]]));
  });
  for(const [a,d] of Object.entries(data.policies)){
    const r=recorded.policies[a];
    assert.deepEqual(d.points, r.observed_cost_rate_by_cap);
    assert.deepEqual(d.adjusted, [r.lo_pp,r.hi_pp]);
    if(a==='salvage')continue;
    const c=contrasts.find(v=>v.group==='all'&&v.left==='salvage'&&v.right===a);
    assert.deepEqual(d.original,[+c.lo_pp,+c.hi_pp]);
  }
});

test('switching spend rules exposes the sign reversal, and the slider stays in support',()=>{
  for(const width of [260,720]){
    const el=openReport(width);
    assert.equal(el('gap').textContent,'+2.31 percentage points');
    assert.equal(el('tb').textContent,'50.75');
    assert.equal(el('cb').textContent,'41.26');
    el('cost').onclick();
    assert.equal(el('gap').textContent,'−3.20 percentage points');
    assert.equal(el('cb').textContent,'50.75');
    assert.equal(el('cc').textContent,'40.74%');
    assert.equal(el('tc').textContent,'37.55%');
    assert.equal(el('cost')['aria-pressed'],'true');
    assert.match(el('ci').textContent,/−4.83 to −1.64/);
    for(const a of ['repeated','retry','branch','prefix']){
      el('other').value=a;
      el('other').onchange();
      for(const [idx,limit] of ['min','max'].entries()){
        const r=recorded.policies[a];
        const u=+el('mean')[limit];
        assert.equal(u,r.common_spend_interval[idx]);
        el('mean').value=String(u);
        el('mean').oninput();
        assert.equal(el('cb').textContent,el('tb').textContent);
        assert.equal(el('ci').textContent,'Exploratory projection');
        assert.doesNotMatch(el('chart').innerHTML,/NaN|undefined/);
        const diff=el('gap').textContent.replace('−','-');
        assert.equal(+diff.split(' ')[0],+r.difference_at_endpoints_pp[idx].toFixed(2));
      }
      el('reset').onclick();
      assert.equal(el('amount').textContent,'50.75 units');
      assert.equal(el('ca').textContent,(100*recorded.policies[a].probability_96).toFixed(1)+'%');
    }
    el('cap').onclick();
    assert.equal(el('costbox').hidden,true);
    assert.equal(el('gap').textContent,'+0.56 percentage points');
  }
});
