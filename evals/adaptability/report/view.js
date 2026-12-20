const $=id=>document.getElementById(id), {totals,offline,examples}=JSON.parse($('payload').textContent);
const arms=['relational','ontology'], names=['Relational','Ontology'];
const changes={
 T1:['Control changes hands','An acquired company brings its controlled subsidiary into the group. A larger minority interest alone changes nothing.'],
 T2:['Contractual control','An approved management agreement can confer control even when equity control has expired. An advisory mandate cannot.'],
 T3:['Reporting exclusions','Exclude a branch only for the affected report. A second permitted path can keep a descendant in scope.'],
 T4:['Guarantor review','Review an external guarantor separately. Keep the borrower group’s total unchanged and stop after one guarantee link.'],
 T5:['Late corrections','Reconstruct the original and restated membership at a single valuation date, using separate knowledge cutoffs.'],
 T6:['Weighted commitments','Apply a 50% weight to unused commitments in one scenario. Leave the original measure intact.']
};
const labels={P:'Positive',B:'Boundary',N:'Negative',D:'Restricted'};
const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const fmt=n=>n.toLocaleString('en-US');
function table(id,spec){
 $(id).innerHTML=spec.map(([label,fn])=>'<tr><td>'+label+'</td>'+arms.map(a=>'<td>'+fn(totals[a])+'</td>').join('')+'</tr>').join('');
}
table('offline',[
 ['First-attempt transfers',t=>'<span class="score">'+t.reused+' / 12</span>'],
 ['Relationship and policy transfers',t=>t.targeted+' / 8'],
 ['Consumer checks passed',t=>t.checks+' / 72'],
 ['Tickets requiring a backend edit',t=>t.changes+' / 6'],
 ['Downstream client edits',t=>t.client_edits],
 ['Repairs after first evaluation',t=>t.repair_edits],
]);
table('online',[
 ['Live executions passed',t=>'<span class="score">'+t.passes+' / '+t.attempts+'</span>'],
 ['Restricted requests handled correctly',t=>t.denials+' / 18'],
 ['API requests',t=>t.requests],
 ['Business tool calls',t=>t.calls],
 ['Median response time',t=>(t.median_ms/1000).toFixed(2)+' s'],
 ['Input tokens',t=>fmt(t.inputs)],['Cached input',t=>fmt(t.cached)],['Output tokens',t=>fmt(t.outputs)],
 ['Estimated API cost',t=>'$'+(t.cost_nano/1e9).toFixed(5)]
]);
$('cost').innerHTML='<b>Combined estimated cost &nbsp; $'+((totals.relational.cost_nano+totals.ontology.cost_nano)/1e9).toFixed(5)+'</b> &nbsp; of the approved $0.55 ceiling.';
const pre=x=>'<pre>'+esc(typeof x==='string'?x:JSON.stringify(x,null,2))+'</pre>';
const section=(label,x)=>'<details><summary>'+label+'</summary>'+pre(x)+'</details>';
const ticketKeys=Object.keys(changes);
for(const [ticket,[name,brief]] of Object.entries(changes)){
 const b=document.createElement('button'); b.className='tile';
 b.innerHTML='<span class="row"><span class="eyebrow">'+ticket+' · '+(['T1','T6'].includes(ticket)?'Control case':'Policy change')+'</span><span class="mini">Inspect ↗</span></span><strong>'+name+'</strong><span class="muted">'+brief+'</span>'+arms.map((arm,i)=>{
  const x=offline[ticket+'-'+arm];
  return '<small><span>'+names[i]+'</span><span>'+Object.keys(labels).map(key=>'<i class="mark '+(Object.values(examples[ticket+'-'+key].offline[arm].grades).every(Boolean)?'ok">✓':'bad">×')+'</i>').join('')+x.reused+' of 2 reused</span></small>';
 }).join('');
 b.onclick=()=>show(ticket,'P');
 $('tickets').append(b);
}
function show(t,k){
 const item=examples[t+'-'+k];
 $('label').textContent=t+' / '+changes[t][0];
 let out='<div class="tab">'+Object.entries(labels).map(([key,name])=>'<button class="btn" data-k="'+key+'" aria-pressed="'+String(k===key)+'">'+name+'</button>').join('')+'</div>';
 out+='<div class="expect"><b>'+esc(item.condition)+'</b><p>'+esc(item.question)+'</p></div>';
 out+=arms.map((arm,i)=>{
  const variant=offline[t+'-'+arm], e=item.offline[arm], runs=item.live[arm];
  const score=runs.filter(r=>r.checks.passed).length;
  let text='<section class="box"><div class="row"><h2>'+names[i]+'</h2><span class="tag ok">'+variant.reused+' / 2 transfers</span></div>';
  text+='<div class="checks">'+Object.entries(e.grades).map(([client,passed])=>'<span>'+(passed?'✓ ':'× ')+({credit:'Credit',batch:'Portfolio',audit:'Audit'})[client]+'</span>').join('')+'</div>';
  if(e.credit.denied)text+='<p class="denial">Denied before reading monetary facts. No portfolio rows persisted.</p>';
  else{
   for(const row of e.credit){
    text+='<p><strong>$'+fmt(row.usage)+'</strong> · '+esc(row.policy)+' · as known '+row.cut.slice(0,10)+'</p><div class="help">'+row.members.map(id=>esc(item.names[id])).join(' · ')+'</div>';
    if(row.review.length)text+='<div class="help">Review only — '+row.review.map(id=>esc(item.names[id])).join(', ')+'</div>';
   }
  }
  text+=section('Backend change · +'+variant.added+' / −'+variant.removed, variant.diff||'No source edit. The data change was sufficient.');
  text+=section('Portfolio · '+e.rows+' rows saved across all groups',e.batch.length?e.batch:'Access denied');
  text+=section('Reverse audit · decisions and source assertions',{proof:e.audit,sources:e.assertions});
  text+='<h3 class="drawer-title">Live agent · '+score+' / '+runs.length+' passed</h3>';
  for(const r of runs)text+=section('Run '+r.rep+' · '+(r.checks.passed?'Passed':'Failed')+' · '+(r.ms/1000).toFixed(2)+' s',r);
  return text+'</section>';
 }).join('');
 $('trace').innerHTML=out;
 $('trace').querySelectorAll('[data-k]').forEach(b=>b.onclick=()=>{show(t,b.dataset.k);$('trace').querySelector('[aria-pressed=true]').focus()});
 if(!$('drawer').open)$('drawer').showModal();
 $('drawer').scrollTop=0;
}
$('close').onclick=()=>$('drawer').close();
$('drawer').onclick=e=>{if(e.clientX<$('drawer').getBoundingClientRect().left)$('drawer').close()};
