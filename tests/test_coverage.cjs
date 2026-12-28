const assert = require('node:assert/strict')
const test = require('node:test')
const { portfolioCoverage } = require('../demo/workspace.js')

const group = { gross_usd: 200, drawn_usd: 50, undrawn_usd: 100, grade: 'A' }
const report = (rows) => ({ rows, total: rows.length, summary: { status: 'partial' } })

test('expired ratings do not reduce exposure coverage, including beyond page one', () => {
  const rows = Array.from({ length: 258 }, (_, i) =>
    i < 244 ? group : { ...group, grade: null, grade_issue: 'stale' })
  assert.equal(portfolioCoverage(report(rows)),
    '14 of 258 groups require a credit rating review. Exposure coverage is complete.')
})
test('unknown exposures and missing groups stay visible', () => {
  const incomplete = report([group, { ...group, gross_usd: null, grade: null }])
  assert.match(portfolioCoverage(incomplete), /unverified for 1 of 2/)
  assert.doesNotMatch(portfolioCoverage(incomplete), /coverage is complete/)
  assert.match(portfolioCoverage({ ...incomplete, total: 3 }), /could not be fully verified/)
  assert.match(portfolioCoverage({ ...incomplete, summary: { predicate_unknown: 1 } }), /could not be fully verified/)
})
