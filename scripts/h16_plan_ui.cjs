// Run operator-authored plans in the ordinary UI. Kept separate from agent checks.
const {chromium}=require('playwright'),fs=require('node:fs'),assert=require('node:assert/strict')
process.umask(0o077)
const base='output/v16/'+process.argv[2]
const samples=JSON.parse(fs.readFileSync(base+'/'+process.argv[3])).filter(r=>r.channel==='REST')
const cases=samples.filter(r=>r.operation==='query').map(r=>r.arguments.plan)
const expected=samples.filter(r=>r.operation==='page').map(r=>r.response.rows)
const folder=fs.mkdtempSync('output/v16/plan-ui-')
async function main(){
 console.log(folder)
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true})
 try{
 for(const channel of ['REST','MCP']){
   const pg=await browser.newPage({viewport:{width:1350,height:930}})
   await pg.goto('http://127.0.0.1:8896/')
   await pg.waitForFunction(()=>document.querySelector('#day').value)
   await pg.selectOption('#channel',channel)
   await pg.selectOption('#release',cases[0].release)
   await pg.selectOption('#day',cases[0].as_of)
   await pg.click('#advanced summary')
   let prior=null
   const trace=[]
   try{
    for(const [i,sample] of cases.entries()){
     const plan={...sample,parent_ticket:i%2?prior:null}
     await pg.fill('#plan',JSON.stringify(plan,null,2))
     const result=pg.waitForResponse(r=>r.url().endsWith('/call')&&r.request().postDataJSON().op==='page',{timeout:120000})
     await pg.click('#run')
     const page=await result
     const data=await page.json()
     prior=page.request().postDataJSON().args.ticket
     trace.push({plan,data})
     assert.equal(page.request().postDataJSON().channel,channel)
     assert.deepEqual(data.rows,expected[i])
     await pg.waitForFunction(n=>document.querySelectorAll('#results tbody td').length===n+1,Object.keys(data.rows[0]).length)
     await pg.click('#advanced summary')
     await pg.screenshot({path:folder+'/'+channel+'-'+i+'.png',fullPage:true})
     await pg.click('#advanced summary')
     console.log(channel,i,'matched')
    }
   }finally{
    fs.writeFileSync(folder+'/'+channel+'.json',JSON.stringify(trace))
    await pg.close()
   }
 }
 }finally{await browser.close()}
}
main().catch(e=>{console.error(e.message.slice(0,160));process.exitCode=1})
