'use strict';
const $=id=>document.getElementById(id);
const {cases,traces,summary:s,prompts}=JSON.parse($('data').textContent);
const arms=['sql','guided','sparql'];
const names={sql:'SQL',guided:'SQL + ontology',sparql:'SPARQL + ontology'};
const types={novel:'Cross-domain',simple:'Simple controls',unsupported:'Missing data',restricted:'Restricted'};
const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const fmt=n=>Number(n).toLocaleString('en-US');
const dollars=n=>'$'+(n/1e9).toFixed(5);
const seconds=n=>(n/1000).toFixed(2)+' s';
const reps=[1,2,3];
const get=(k,a,n)=>traces[[k,n,a].join('-')];
const tag=(ok,y='Pass',n='Miss')=>'<span class="tag '+(ok?'ok':'bad')+'">'+(ok?y:n)+'</span>';
const code=x=>'<pre>'+esc(typeof x==='string'?x:JSON.stringify(x,null,2))+'</pre>';
const showValue=a=>!a?'No submission':a.status==='answer'?fmt(a.value):esc(a.status);
const all=s.total.all;
$('size').textContent='18 questions × 3 repetitions per configuration. Time, query count, and API cost cover the cross-domain runs only.';
$('totals').innerHTML=arms.map(a=>{
 const d=s[a].novel,rate=100*d.passed/d.n;
 return '<tr><td>'+names[a]+'</td><td>'+d.passed+' / '+d.n+'</td><td class="rate">'+rate.toFixed(1)+'%<div class="meter"><span style="width:'+rate+'%"></span></div></td><td data-label="Both replays">'+d.robust+' / '+d.n+'</td><td data-label="Median time">'+seconds(d.median_ms)+'</td><td data-label="Queries">'+d.query_count+'</td><td data-label="API cost">'+dollars(d.cost_nano)+'</td></tr>';
}).join('');
const pair=s.paired?.sql_to_guided.passed;
$('effect').innerHTML=pair?'<b>Effect of adding ontology guidance to SQL</b> &nbsp; '+(pair.delta_pp>0?'+':'')+pair.delta_pp+' percentage points. Guided SQL won '+pair.runs.wins+' paired runs, lost '+pair.runs.losses+', and tied '+pair.runs.ties+'. The exploratory 95% interval spans '+pair.interval.join(' to ')+' points, resampling the 18 questions with their repetitions together.':'Partial preview';
$('methods').innerHTML=arms.map(a=>{const d=s[a];return '<p><b>'+names[a]+'</b> · '+d.all.passed+' / '+d.all.n+' overall. Simple controls '+d.simple.passed+'/'+d.simple.n+', missing data '+d.unsupported.passed+'/'+d.unsupported.n+', restricted '+d.restricted.passed+'/'+d.restricted.n+'.</p>'}).join('');
$('prompts').innerHTML=arms.map(a=>'<details class="spacer"><summary>'+names[a]+' instructions</summary>'+code(prompts[a])+'</details>').join('');
$('foot').textContent=all.n+' agent runs · '+all.requests+' Responses API requests · '+all.query_count+' query calls · '+dollars(all.cost_nano)+' estimated from reported tokens · Synthetic data';
function render(){
 const out=[];
 let category='',count=0;
 for(const c of cases){
  if($('filter').value && $('filter').value!==c.kind)continue;
  const rows=arms.flatMap(a=>reps.map(n=>get(c.key,a,n))).filter(Boolean);
  if($('outcome').value==='miss'&&!rows.some(r=>!r.grade.passed))continue;
  if($('outcome').value==='replay'&&!rows.some(r=>r.grade.passed&&Object.values(r.replay).some(t=>!t.correct)))continue;
  if(category!==c.kind){category=c.kind;out.push('<div class="category">'+types[category]+'</div>')}
  count++;
  const marks=arms.map(a=>'<span class="triple">'+reps.map(n=>{
   const r=get(c.key,a,n);
   if(!r)return '·';
   const ok=r.grade.passed;
   return '<span class="mark '+(ok?'ok':'bad')+'" aria-label="'+names[a]+' '+n+(ok?' passed':' missed')+'">'+(ok?'✓':'×')+'</span>'
  }).join('')+'</span>').join('');
  out.push('<button class="case" data-key="'+c.key+'"><span><b>'+c.key+'</b>'+esc(c.question)+'</span>'+marks+'</button>');
 }
 $('cases').innerHTML=out.join('')||'<p class="empty">No questions match both filters.</p>';
 $('shown').textContent=count+' of 30';
}
function card(r,a){
 if(!r)return '';
 const ans=r.answer;
 const record=r.grade.ids_and_measure;
 const calls=r.calls.map((v,n)=>'<details '+(ans?.evidence===n+1?'open':'')+'><summary>Query '+(n+1)+' · '+esc(v.args.measure)+' · '+v.ms+' ms '+(ans?.evidence===n+1?' · Cited':'')+'</summary>'+code(v.args.text)+'<b>Tool result</b>'+code(v.result)+'</details>').join('');
 const replay=Object.entries(r.replay).map(([v,t])=>'<details><summary>'+({base:'Original snapshot',loss:'Remove matches',gain:'Add subsidiary'})[v]+' &nbsp; '+tag(t.correct)+'</summary>Expected '+fmt(t.expected)+' · '+esc(t.ids.join(', ')||'No records')+code(t.observed)+'</details>').join('');
 return '<section class="box tracecard"><div class="row"><h3>'+names[a]+'</h3>'+tag(r.grade.passed)+'</div><div class="smallrow">'+r.requests+' requests · '+seconds(r.ms)+' · '+dollars(r.cost)+'</div>Submitted <b>'+showValue(ans)+'</b> · '+esc(r.status)+(record?' · IDs and measure verified':'')+calls+'<details><summary>Submission</summary>'+code(ans)+'</details>'+replay+'</section>'
}
function detail(k,n=1){
 const c=cases.find(t=>t.key===k);
 $('label').textContent=c.key+' / '+types[c.kind];
 $('detail').innerHTML='<h2 id="question">'+esc(c.question)+'</h2><div class="expect"><b>Expected &nbsp; '+showValue(c)+'</b> '+(c.ids?' · '+esc(c.measure)+'<div class="help">'+esc(c.ids.join(', '))+'</div>':'')+'</div><div class="buttons">'+reps.map(i=>'<button class="btn" data-rep="'+i+'" aria-pressed="'+(i===n)+'">Run '+i+'</button>').join('')+'</div>'+arms.map(a=>card(get(k,a,n),a)).join('')+(c.reference?'<details><summary>Evaluator queries</summary><h3>SQL</h3>'+code(c.reference.sql)+'<h3>SPARQL</h3>'+code(c.reference.sparql)+'</details>':'');
 $('detail').querySelectorAll('[data-rep]').forEach(b=>b.onclick=()=>{detail(k,+b.dataset.rep);$('detail').querySelector('[aria-pressed=true]').focus()});
 if(!$('trace').open)$('trace').showModal();
 $('trace').scrollTop=0;
}
$('filter').onchange=$('outcome').onchange=render;
$('cases').onclick=e=>{const b=e.target.closest('[data-key]');if(b)detail(b.dataset.key)};
$('close').onclick=()=>$('trace').close();
render();

const example=JSON.parse($('data').textContent).example;
if(example){
 const panel=$('example');
 panel.hidden=false;
 panel.innerHTML='<div class="eyebrow">Trace spotlight &nbsp; / &nbsp; Q03 · Run 1</div><h2>The right amount from a reversed relationship</h2><p class="spacer">Lakespring Mining’s parent company was the only member that qualified. The generated SPARQL followed <code>groupMember</code> backwards, yet still found the parent because each group includes itself. Adding a qualifying subsidiary exposed the error.</p><table class="spacer"><thead><tr><th>Query</th><th>Original</th><th>With subsidiary</th></tr></thead><tbody>'+['generated','manual'].map(k=>'<tr><td>'+(k==='manual'?'Manual correction':'Agent query')+'</td><td>$'+fmt(example.original[k].value)+'</td><td>$'+fmt(example.added[k].value)+'</td></tr>').join('')+'</tbody></table><p class="help">The offline correction used the inverse relationship <code>memberOf</code>. It did not change the score. <button id="jump">Inspect the three agent traces</button></p>';
 $('jump').onclick=()=>detail('Q03',1);
}

