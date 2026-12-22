// Open the private local report offline, without making any model or service calls.
const {chromium} = require('playwright')
const {pathToFileURL} = require('node:url')
const assert = require('node:assert/strict')
async function check() {
  const b=await chromium.launch({executablePath:process.env.CHROME_PATH||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true})
  try {
    const page=await b.newPage({offline:true})
    const errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.goto(pathToFileURL('output/v16/half1/report.html').href)
    assert.equal(await page.locator('article').count(),116)
    assert.equal(await page.locator('section').count(),232)
    await page.fill('#search','G3.same_sibling')
    assert.equal(await page.locator('article:visible').count(),1)
    await page.locator('article:visible summary').first().click()
    assert.match(await page.locator('article:visible').innerText(),/false/)
    await page.fill('#search','')
    await page.selectOption('#mode','review')
    assert((await page.locator('article:visible').count())>0)
    assert.deepEqual(errors,[])
    console.log('Private report verified. 116 question cards and 232 channel records.')
  }finally {await b.close()}
}
check().catch(e=>{console.error(e.message.slice(0,100)); process.exitCode=1})
