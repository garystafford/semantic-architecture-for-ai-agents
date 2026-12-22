// Real browser verification. Store only private screenshots and interaction receipts.
const {chromium}=require("playwright"),fs=require("node:fs"), assert=require("node:assert/strict")
process.umask(0o077)
async function main(){
 const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true})
 const dir=fs.mkdtempSync('output/v16/ui-')
 console.log(dir)
 try{
 for(const channel of ['REST','MCP']){
  const page=await browser.newPage({viewport:{width:1460,height:960}})
  const trace=[]
  page.on('response',async r=>{if(r.url().endsWith('/call'))try{trace.push([r.request().postDataJSON(),await r.json()])}catch{}})
  page.on('pageerror',e=>console.error('page',e.message))
  try{
  await page.goto('http://127.0.0.1:8896/')
  await page.waitForFunction(()=>document.querySelector('#day').value)
  await page.selectOption('#channel',channel)
  await page.selectOption('#day','2025-12-31')
  await page.click('#find')
  await page.locator('#findings button').first().click()
  const question='Show this company’s name, registered country and principal activity.'
  await page.fill('#q',question)
  await page.click('#advanced summary')
  await page.selectOption('#source','parties')
  await page.click('#compose')
  await page.waitForFunction(()=>document.getElementById('plan').value)
  let plan=JSON.parse(await page.inputValue('#plan'))
  assert.equal(plan.subjects.length,1)
  plan.select={name:'$name',country:'$country',activity:'$activity'}
  await page.fill('#plan',JSON.stringify(plan,null,2))
  await page.click('#run')
  await page.waitForSelector('#results tbody tr',{timeout:90000})
  const baseline=await page.locator('#results tbody td').allTextContents()
  assert.equal(baseline.length,4)
  await page.locator('#results button').first().click()
  await page.waitForSelector('#side:not([hidden])')
  await page.reload()
  await page.selectOption('#channel',channel)
  await page.click('#resume')
  await page.waitForSelector('#results tbody tr')
  assert.deepEqual(await page.locator('#results tbody td').allTextContents(),baseline)
  if(process.argv.includes('model')){
   await page.fill('#q',question)
   await page.click('#ask')
   await page.waitForFunction(()=>document.querySelector('#state').innerText==='complete'||document.querySelector('#notice').innerText.length>0,null,{timeout:240000})
   const answer=await page.locator('#results tbody td').allTextContents()
   assert(baseline.slice(1).every(v=>answer.includes(v))&&trace.some(([a,r])=>a.op==='ask'&&r.ticket),'agent answer differs')
   await page.fill('#q','Now also show the credit grade for that same company. Keep the three previous columns.')
   let before=trace.filter(([a])=>a.op==='page').length
   await page.click('#ask')
   await page.waitForFunction(()=>document.querySelector('#state').innerText==='complete'||document.querySelector('#notice').innerText.length>0,null,{timeout:240000})
   const amended=await page.locator('#results tbody td').allTextContents()
   assert(trace.filter(([a])=>a.op==='page').length>before&&amended.length>4&&baseline.slice(1).every(v=>amended.includes(v)),'follow-up incomplete')
  }
  console.log(channel,'browser passed',trace.length)
  }catch(ex){console.log(channel,'FAIL',ex.message.slice(0,130),await page.textContent('#notice'));process.exitCode=1}
  finally{
   await page.screenshot({path:dir+'/'+channel+'.png',fullPage:true})
   fs.writeFileSync(dir+'/'+channel+'.json',JSON.stringify(trace))
   await page.close()
  }
 }
 }finally{await browser.close()}
}
main().catch(e=>{console.error(e.message);process.exitCode=1})
