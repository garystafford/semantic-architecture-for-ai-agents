// Run the frozen reviewer questions without disclosing expectations to the UI or model.
const {chromium}=require('playwright'),fs=require('node:fs')
process.umask(0o077)
const base='output/v16/'+process.argv[2]
const expected=JSON.parse(fs.readFileSync(base+'/expected.json'))
const dir=fs.mkdtempSync('output/v16/reviewer-ui-')
const tasks=[
 ['q1','At December 31, 2025, what percentage of worldwide group exposure remains after excluding half the undrawn commitments? Show gross, drawn and undrawn amounts.','Use the parent alone. How many percentage points does that change the answer?'],
 ['q2','How many '+expected.q2.currency+' servicing entries were booked in December 2025 for this subsidiary, and what were the positive total, negative total and net? Use all confirmed servicing accounts.', 'Compare that net with the worldwide group in the same currency. Show the date and signed amount of the largest decrease, including ties.']
]
async function main(){
 console.log(dir)
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true})
 try{
  for(const [id,first,next] of tasks)for(const channel of ['REST','MCP']){
   const pg=await browser.newPage({viewport:{width:1400,height:940}})
   const trace=[]
   pg.on('response',async r=>{if(r.url().endsWith('/call'))try{trace.push({action:r.request().postDataJSON(),result:await r.json()})}catch{}})
   const prefix=dir+'/'+id+'-'+channel
   try{
    await pg.goto('http://127.0.0.1:8896/')
    await pg.waitForFunction(()=>document.querySelector('#day').value)
    await pg.selectOption('#day','2025-12-31')
    await pg.selectOption('#channel',channel)
    await pg.fill('#search',expected[id].name)
    await pg.click('#find')
    await pg.locator('#findings button').filter({hasText:expected[id].party}).click()
    for (const [index,question] of [first,next].entries()){
     await pg.fill('#q',question)
     const response=pg.waitForResponse(r=>r.url().endsWith('/call')&&r.request().postDataJSON().op==='ask',{timeout:420000})
     await pg.click('#ask')
     const plan=await (await response).json()
     if(plan.ticket)await pg.waitForFunction(()=>['complete','partial','empty','failed','cancelled'].includes(document.querySelector('#state').textContent)||document.querySelector('#notice').textContent.length>0,null,{timeout:600000})
     console.log(id,channel,index,plan.plan?.source||'no plan',await pg.textContent('#state'))
     fs.writeFileSync(prefix+'-'+index+'.txt',await pg.locator('main').innerText())
     await pg.screenshot({path:prefix+'-'+index+'.png',fullPage:true})
     if(!plan.ticket)break
    }
   }catch(e){console.log(id,channel,'error',e.message.slice(0,100))}
   finally{fs.writeFileSync(prefix+'.json',JSON.stringify(trace));await pg.close()}
  }
 }finally{await browser.close()}
}
main().catch(e=>{console.error(e.message);process.exitCode=1})
