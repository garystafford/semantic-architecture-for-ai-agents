// A server-side wait ends on completion, failure, or cancellation.
async function waitForReport(ticket, wait, { active = () => true } = {}) {
  if (!active()) return null
  const status = await wait(ticket)
  if (!active()) return null
  if (!['completed', 'failed', 'cancelled', 'expired'].includes(status.state))
    throw Error('No terminal job state')
  return status
}

if (typeof module !== 'undefined') module.exports = { waitForReport }
