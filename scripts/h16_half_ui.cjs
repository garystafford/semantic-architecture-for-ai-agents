// Exercise the ordinary analyst UI on the isolated test host. Never read answer keys.
const fs = require('node:fs'), {chromium} = require('playwright'), assert=require('node:assert/strict')
process.umask(0o077)
const base='output/v16/half1', read=(f)=>JSON.parse(fs.readFileSync(base+'/'+f,'utf8'))
const cases=read('questions.json'), index=read('index.json'), roles=['analyst','retail','combined','aggregate','aggregate2','scenario']
const gate=fs.readFileSync(base+'/test-session','utf8').trim()
const phase=process.argv[2], dir=base+'/ui'
fs.mkdirSync(dir,{recursive:true,mode:0o700})
const send=(p,op,args)=>p.evaluate(async ({op,args})=>{try{return await call(op,args)}catch(e){notify(e.message,true);return {error:e.message}}},{op,args})
const label=(p,id)=>p.locator('#'+id).innerText()
async function run(browser,key,channel) {
 const job=cases[key], tag=key+'.'+channel, file=dir+'/'+tag+'.json'
 if(fs.existsSync(file)||fs.existsSync(base+'/HALT')) return
 const page=await browser.newPage({viewport:{width:1420,height:915},extraHTTPHeaders:{'x-validation-access':gate,'x-validation-tag':tag}})
 page.setDefaultTimeout(16000)
 const log={tag,started:Date.now(),events:[],errors:[],views:[]}, pending=[]
 page.on('response',r=>{if(r.url().endsWith('/call')){
  const item={req:r.request().postDataJSON(),status:r.status()}
  log.events.push(item)
  pending.push(r.json().then(data=>item.result=data).catch(()=>item.unreadable=true))
 }})
 page.on('pageerror',err=>log.errors.push(err.message.slice(0,150)))
 async function view(stage){
  log.views.push({stage,text:await page.locator('main').innerText(),state:await label(page,'state'),notice:await label(page,'notice')})
 }
 async function action(sel,op){
  const res=page.waitForResponse(r=>r.url().endsWith('/call')&&r.request().postDataJSON().op===op,{timeout:op==='ask'?490000:30000})
  await page.click(sel)
  const result=await (await res).json()
  await page.waitForTimeout(65)
  return result
 }
 async function waitPage(){
  await page.waitForFunction(()=>['complete','partial','empty','failed','cancelled','Confirmed','Completed','Clarification needed'].includes(document.querySelector('#state').textContent)||!!document.querySelector('#notice').textContent,null,{timeout:70000})
 }
 try{
  await page.goto('http://127.0.0.1:'+(8910+roles.indexOf(job.role))+'/')
  await page.waitForFunction(()=>!!document.querySelector('#day').value)
  await page.selectOption('#channel',channel)
  await page.selectOption('#day',job.day)
  if(job.blocked){
    const catalog=await send(page,'discover',{})
    const release=job.release||('h16h'+index[key].variant_digest.slice(0,9))
    assert(!catalog.releases.includes(release))
    const probe=await send(page,'find',{name:release,kind:'parties',q:'',as_of:job.day})
    assert(probe.error)
    await view('withheld')
    return
  }
  assert.equal((await page.selectOption('#release',job.release))[0],job.release)
  if(job.subject){
    await page.fill('#search','R'+job.subject)
    await action('#find','find')
    await page.locator('#findings button').filter({hasText:new RegExp(' · parties · '+job.subject+'$')}).first().click()
  }
  await page.fill('#q',job.question)
  const result=await action('#ask','ask')
  if(result.ticket){
    if(job.ops.includes('cancel')){
      await send(page,'cancel',{ticket:result.ticket})
      log.cancellation=await send(page,'status',{ticket:result.ticket})
      await page.waitForTimeout(1400)
    } else {
      if(job.ops.includes('disconnect')){
        await page.reload()
        await page.waitForFunction(()=>!!document.querySelector('#day').value)
        await page.selectOption('#channel',channel)
        await page.click('#resume')
      }
      await waitPage()
    }
  }
  await view('agent')
  if(phase==='preflight')await page.screenshot({path:dir+'/'+tag+'.png',fullPage:true})
  if(!result.ticket)return
  for(const op of job.ops){
   if(['cancel','disconnect'].includes(op))continue
   if(op==='assess'||op==='scenario'){
    if(!await page.locator('#policy').isVisible()) {log.errors.push('scenario unavailable');continue}
    await page.locator('#policy').evaluate(e=>e.open=true)
    await action('#'+op,op)
   }else if(op==='next'){
    if(!await page.isEnabled('#next')){log.errors.push('no next page');break}
    await action('#next','page')
   }else if(op==='explain'){
    if(!await page.locator('#results button').count()){log.errors.push('no evidence button');continue}
    await action('#results button:first-of-type','explain')
   }else if(['screen','all'].includes(op)){
    const field=Object.keys(result.plan.select).find(k=>result.plan.select[k]==='$gross_usd')
    if(!field || !(await page.locator('#amount option').evaluateAll(o=>o.map(i=>i.value))).includes(field)){log.errors.push('no additive gross');continue}
    await page.selectOption('#amount',field)
    await action('#'+op,'total')
   }else if(op==='other_population'){
    const released=cases['C2.boundary'].release
    assert.equal((await page.selectOption('#release',released))[0],released)
    await action('#find','find')
   }else if(['duplicate','changed'].includes(op)){
    const request=log.events.find(e=>e.req.op==='ask').req
    const files=fs.readdirSync(base+'/host').filter(f=>f.endsWith('.json')).sort((a,b)=>fs.statSync(base+'/host/'+b).mtimeMs-fs.statSync(base+'/host/'+a).mtimeMs)
    let args
    for(const f of files){
      let a; try{a=read('host/'+f)}catch{continue}
      if(a.interaction===request.session&&a.action==='ask'){args=a.trace.find(x=>x.operation==='query'&&x.response.ticket===result.ticket)?.arguments;break}
    }
    assert(args)
    if(op==='changed')args.plan.where=false
    log.replay=await send(page,'query',args)
    log.replayOK=op==='changed'?log.replay.error==='idempotency key already bound':log.replay.ticket===result.ticket
   }
   await view(op)
  }
 }catch(e){log.errors.push(e.message.slice(0,250))}
 finally{
  await Promise.allSettled(pending)
  log.finished=Date.now()
  fs.writeFileSync(file,JSON.stringify(log),{flag:'wx'})
  console.log(tag,log.views.map(v=>v.stage+'='+v.state).join('/'),log.errors.length)
  await page.close()
 }
}
async function main(){
 assert(['controls','preflight','run'].includes(phase))
 if(phase==='run')assert(fs.existsSync(base+'/preflight-verified.json'))
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true})
 try{
  let tasks=Object.keys(cases).filter(k=>phase==='controls'?cases[k].blocked:phase==='preflight'?k==='F8.approved':!cases[k].blocked&&k!=='F8.approved')
  if(phase==='run'){
    const families=[...new Set(tasks.map(k=>k.split('.')[0]))],buckets=families.map(f=>tasks.filter(k=>k.startsWith(f+'.')))
    tasks=[]
    while(buckets.some(x=>x.length))for(const b of buckets)if(b.length)tasks.push(b.shift())
  }
  const queue=tasks.flatMap(k=>['REST','MCP'].map(ch=>[k,ch]))
  async function worker(){
    while(queue.length&&!fs.existsSync(base+'/HALT')) await run(browser,...queue.shift())
  }
  await Promise.all(Array.from({length:phase==='preflight'?1:4},worker))
 }finally{await browser.close()}
}
main().catch(e=>{console.error(e.message);process.exitCode=1})
