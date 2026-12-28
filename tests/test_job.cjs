const assert = require('node:assert/strict')
const test = require('node:test')
const { waitForReport } = require('../demo/job.js')

for (const state of ['completed', 'failed', 'expired', 'cancelled']) {
  test('one server wait for ' + state, async () => {
    let calls = 0
    const result = await waitForReport('one', async ticket => {
      assert.equal(ticket, 'one')
      calls++
      return { state }
    })
    assert.equal(result.state, state)
    assert.equal(calls, 1)
  })
}
test('a nonterminal response is never polled', async () => {
  let calls = 0
  await assert.rejects(waitForReport('one', async () => {
    calls++
    return { state: 'running' }
  }), /terminal/)
  assert.equal(calls, 1)
})
test('ignore a stale response after switching reports', async () => {
  let current = true
  const result = await waitForReport('one', async () => {
    current = false
    return { state: 'completed' }
  }, { active: () => current })
  assert.equal(result, null)
})
test('a transport error does not replay the job', async () => {
  let calls = 0
  await assert.rejects(waitForReport('one', async () => {
    calls++
    throw Error('disconnected')
  }), /disconnected/)
  assert.equal(calls, 1)
})
