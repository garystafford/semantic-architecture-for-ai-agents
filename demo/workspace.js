// Operational views consume the same authenticated reports as the analyst.
// No source credentials, independent financial calculations or local portfolio.
const systemName = {
  Fuseki: 'Knowledge graph',
  kyc: 'KYC',
  core: 'Core banking',
  lending: 'Lending',
  risk: 'Risk',
  trading: 'Trading',
  graph: 'Knowledge graph',
  ontology: 'Knowledge graph',
}
const engine = {
  kyc: 'MongoDB',
  core: 'PostgreSQL',
  lending: 'MySQL',
  risk: 'PostgreSQL',
  trading: 'ClickHouse',
}
const friendly = (name) =>
  systemName[name] || directories[name]?.[0] || reports[name]?.[0] || String(name).replaceAll('_', ' ')
const utcInput = (t) => t + (t.length === 16 ? ':00Z' : 'Z')
const stampText = (t) => (t ? String(t).replace('T', ' ').slice(0, 19) : 'Unavailable')
const displayDate = (t) =>
  t
    ? new Intl.DateTimeFormat('en-US', {
        month: 'short',
        day: 'numeric',
        year: 'numeric',
        timeZone: 'UTC',
      }).format(new Date(t.slice(0, 10) + 'T00:00:00Z'))
    : 'Unknown'
const box = (cls, ...items) => {
  const host = node('div', '', cls)
  host.append(...items)
  return host
}
const badge = (text, warn = false) => node('span', text, warn ? 'status warn' : 'status')
const note = (text) => node('p', text, 'note')
const blank = (text) => node('p', text, 'emptyNote')
const loading = (text) => node('div', text, 'wait')
const titleCase = (text) => text.replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase())
// The result status covers every requested field. A missing rating does not
// make a verified exposure unknown. Count across the complete report.
function portfolioCoverage(data) {
  const { rows, total, summary } = data
  if (rows.length !== total || summary.predicate_unknown)
    return 'Group membership could not be fully verified. Review the report before using the totals.'
  if (!total) return 'No groups were returned for this date.'
  const missing = (k) => rows.filter((r) => r[k] == null).length
  const gross = missing('gross_usd')
  const balances = rows.filter((r) => r.drawn_usd == null || r.undrawn_usd == null).length
  const reviews = missing('grade')
  const notes = []
  if (reviews) {
    const expired = rows.filter((r) => r.grade == null && r.grade_issue === 'stale').length
    notes.push(
      expired === reviews
        ? reviews +
            ' of ' +
            total +
            ' groups ' +
            (reviews === 1 ? 'requires' : 'require') +
            ' a credit rating review.'
        : reviews + ' of ' + total + ' groups lack a current credit rating.',
    )
  }
  if (gross) notes.push('Exposure is unverified for ' + gross + ' of ' + total + ' groups.')
  else if (reviews || balances) notes.push('Exposure coverage is complete.')
  if (balances) notes.push('Drawn or undrawn credit is unverified for ' + balances + ' groups.')
  if (Object.hasOwn(rows[0], 'limit_usd') && missing('limit_usd'))
    notes.push('Credit limits are unavailable for ' + missing('limit_usd') + ' groups.')
  if (!notes.length && summary.status === 'partial') notes.push('Some group details are unavailable.')
  return notes.join(' ')
}

if (typeof module !== 'undefined') module.exports = { portfolioCoverage }

function tabulate(headings, rows) {
  const t = node('table', '', 'dataTable')
  const h = t.createTHead().insertRow()
  for (const k of headings) h.append(node('th', k))
  const b = t.createTBody()
  for (const row of rows) {
    const tr = b.insertRow()
    for (const item of row) tr.insertCell().append(item ?? 'Unknown')
  }
  return box('scroll', t)
}
function fact(label, body, desc) {
  const f = box('fact', node('small', label), node('strong', body))
  if (desc) f.append(node('small', desc))
  return f
}
let refreshOps,
  activeOps = null,
  eventType = 'All',
  sheetSerial = 0
function countSignals(systems) {
  return {
    online: systems.filter((s) => s.monitor === 'online').length,
    current: systems.filter((s) => s.coverage === 'current').length,
    synced: systems.filter((s) => s.publication === 'synced').length,
    total: systems.length,
  }
}
async function loadReadiness(v) {
  const target = el('readiness')
  target.hidden = false
  target.replaceChildren(loading('Checking data availability…'))
  try {
    const d = await call('operations', { release: value('release') })
    if (v !== version) return
    const { current, synced, total } = countSignals(d.systems)
    target.replaceChildren(
      node('b', 'Data availability'),
      badge(current + ' of ' + total + ' feeds current', current !== total),
      badge(synced === total ? 'Graph in sync' : synced + ' of ' + total + ' in sync', synced !== total),
      node('small', 'Business date · ' + displayDate(d.business_time)),
      action('Data Operations →', () => changeView('operations'), 'link'),
    )
  } catch (e) {
    if (v === version) target.replaceChildren(node('b', 'Feed status unavailable'), note(e.message))
  }
}
async function loadOperations(v, auto = false) {
  if (!catalog.can_monitor || activeOps === v) return
  activeOps = v
  const pop = value('release')
  if (!auto) {
    el('opsSnapshot').replaceChildren(loading('Reading source and publication checkpoints…'))
    el('eventFeed').replaceChildren()
    el('jobs').replaceChildren()
  }
  try {
    const d = await call('operations', { release: pop })
    if (v !== version || view !== 'operations') return
    if (d.release !== pop) throw Error('Status unavailable for this portfolio. Refresh to retry.')
    const { online, current, synced, total } = countSignals(d.systems)
    const ratio = (n) => n + ' / ' + total
    const head = box(
      'opsTop',
      box(
        'grow',
        node('div', 'Operations snapshot', 'eyebrow'),
        node('h2', 'Banking systems'),
        node('small', 'Business time · ' + stampText(d.business_time) + ' UTC'),
      ),
      fact('Sources online', ratio(online)),
      fact('Feeds current', ratio(current)),
      fact('Graph in sync', ratio(synced)),
    )
    const statuses = {
      online: 'Online',
      current: 'Current',
      synced: 'In sync',
      pending: 'Pending',
      checking: 'Checking',
      delayed: 'Delayed',
      unknown: 'Unverified',
      stale: 'Stale',
    }
    const mark = (s) => badge(statuses[s] || 'Unverified', !['online', 'current', 'synced'].includes(s))
    const sourceList = tabulate(
      [
        'Banking system',
        'Monitor',
        'Complete through · UTC',
        'Coverage',
        'Graph sync',
        'Processed / observed',
      ],
      d.systems.map((s) => [
        box('sourceName', node('b', friendly(s.source)), node('small', engine[s.source])),
        mark(s.monitor),
        stampText(s.through),
        mark(s.coverage),
        mark(s.publication),
        (s.published ?? '—') + ' / ' + (s.observed ?? '—'),
      ]),
    )
    const panel = node('section', '', 'opsCard')
    panel.append(
      head,
      sourceList,
      box(
        'row center opsFoot',
        node(
          'small',
          'Counts show how many source changes the graph worker has processed, including changes that leave relationships intact.',
          'grow',
        ),
        node('small', 'Checked ' + stampText(d.observed_at).slice(11) + ' UTC · refreshes every 15s'),
      ),
    )
    el('opsSnapshot').replaceChildren(panel)
    renderChanges(d)
    renderQueue(d.jobs)
    hide('error')
  } catch (e) {
    if (v === version) {
      el('opsSnapshot').replaceChildren(blank(e.message))
      for (const k of ['eventFeed', 'eventFilters', 'jobs']) el(k).replaceChildren()
    }
  } finally {
    if (activeOps === v) activeOps = null
  }
}
function eventTitle(r) {
  if (r.replaces) return 'Correction · ' + r.replaces
  return (
    {
      post: 'Payment posted',
      reverse: 'Payment reversed',
      rename: 'Name changed',
      identity: 'Identity updated',
      transfer: 'Ownership changed',
      register: 'Registration',
      resolve: 'Dispute resolved',
      dispute: 'Dispute recorded',
      batch: r.operation ? titleCase(r.operation.replaceAll('-', ' ')) : 'Batch delivered',
    }[r.change] || titleCase(r.change)
  )
}
function renderChanges({ events, systems }) {
  const target = el('eventFeed')
  const groups = {
    All: () => true,
    Deliveries: (r) => r.change === 'batch',
    Ownership: (r) => r.change === 'transfer',
    Payments: (r) => ['post', 'reverse'].includes(r.change),
    Corrections: (r) => r.replaces,
  }
  const available = Object.keys(groups).filter((k) => k === 'All' || events.some(groups[k]))
  if (!available.includes(eventType)) eventType = 'All'
  el('eventFilters').replaceChildren(
    ...available.map((k) => {
      const button = action(k, () => {
        eventType = k
        renderChanges({ events, systems })
      })
      button.setAttribute('aria-pressed', String(eventType === k))
      return button
    }),
  )
  target.replaceChildren()
  if (systems.some((s) => s.published == null))
    target.append(blank('Some source histories could not be verified.'))
  const visible = events.filter(groups[eventType])
  if (!visible.length) target.append(blank('No matching changes in the recent source history.'))
  for (const e of visible) {
    const meta = box(
      'grow',
      node('strong', eventTitle(e)),
      ...(e.operation === e.target ? [] : [node('small', e.target)]),
      node('small', 'Recorded ' + stampText(e.recorded) + ' UTC · Effective ' + displayDate(e.effective)),
    )
    const item = box('event', node('span', friendly(e.source), 'sys'), meta)
    if (e.replaces) item.append(action('Compare', () => compareReports(e), 'link'))
    else item.append(badge(e.processed ? 'Processed' : 'Pending', !e.processed))
    target.append(item)
  }
}
function renderQueue(items) {
  const total = (state) => items.filter((r) => r.state === state).length
  const q = el('jobs')
  q.replaceChildren(
    box(
      'queueCounts',
      ...['queued', 'running', 'completed', 'failed'].map((s) => fact(titleCase(s), total(s))),
    ),
    note('Most recent reports first'),
  )
  if (!items.length) q.append(blank('Reports you run in this session will appear here.'))
  for (const job of items.slice(0, 12))
    q.append(
      box(
        'event',
        box(
          'grow',
          node('b', titleCase(friendly(job.report))),
          node('small', displayDate(job.as_of) + ' · ' + job.channel),
        ),
        badge(titleCase(job.state), job.state === 'failed'),
      ),
    )
}

// All detail panels run typed, date-bound semantic plans. The browser only lays out their results.
function startSheet(type, title) {
  const seq = ++sheetSerial
  put('inspectionType', type)
  put('inspectionTitle', title)
  const body = el('inspectionBody')
  body.replaceChildren(loading('Reading verified records…'))
  if (!el('inspection').open) el('inspection').showModal()
  body.scrollTop = 0
  return {
    body,
    valid: () => seq === sheetSerial && el('inspection').open,
    fail: (e) => {
      if (seq === sheetSerial) body.replaceChildren(blank(e.message))
    },
  }
}
function fieldsFor(keys) {
  return Object.fromEntries(keys.split(' ').map((key) => [key, '$' + key]))
}
function queryView(source, keys, options = {}) {
  return {
    source,
    release: value('release'),
    as_of: value('day'),
    select: fieldsFor(keys),
    page_size: 100,
    interpretation: 'Review ' + friendly(source),
    ...options,
  }
}
async function detailReport(p, explicitTime = false) {
  const submitted = await call('query', { plan: p, idempotency_key: crypto.randomUUID() }, explicitTime)
  const key = submitted.ticket
  const status = await waitForReport(key, (k) => call('wait', { ticket: k }))
  if (status.state !== 'completed') throw Error(status.error || 'Report ' + status.state)
  return readPages(key)
}
async function readPages(key) {
  const d = await call('page', { ticket: key })
  while (d.next) {
    const more = await call('page', { ticket: key, cursor: d.next })
    d.rows.push(...more.rows)
    d.next = more.next
  }
  return d
}
async function ownershipMap(row, kind) {
  const panel = startSheet('Customer relationships · ' + displayDate(value('day')), row.name)
  try {
    if (kind === 'parties' && !row.root)
      throw Error('No verified parent group is available for this customer.')
    const report = await detailReport(
      queryView('parties', 'party name root root_name control_path ownership_issue grade country', {
        subjects: [row.party],
        subject_scope: 'group_members',
        order: ['name'],
      }),
    )
    if (!panel.valid()) return
    const records = report.rows
    const anchor = records.find((r) => r.party === row.party)
    const root = records.find((r) => r.party === anchor?.root)
    if (!root) throw Error('The group parent could not be verified for this date.')
    // Match the full, already verified control path. Never guess a link from similar names.
    const children = new Map(records.map((r) => [r.party, []]))
    const unresolved = []
    for (const r of records) {
      if (r === root) continue
      const path = r.control_path?.startsWith(r.name + ' → ') ? r.control_path.slice(r.name.length + 3) : null
      const parents = path ? records.filter((p) => p.control_path === path && p.root === r.root) : []
      if (parents.length === 1) children.get(parents[0].party).push(r)
      else unresolved.push(r)
    }
    put('inspectionTitle', root.name)
    const map = box('treeCanvas'),
      info = box('nodeInfo'),
      buttons = new Map()
    const focus = (r) => {
      for (const [id, b] of buttons) b.setAttribute('aria-pressed', String(r.party === id))
      info.replaceChildren(
        node('div', r === root ? 'Group parent' : 'Group member', 'eyebrow'),
        node('h3', r.name),
        node('small', r.party),
        box('pair', fact('Country', r.country ?? 'Unknown'), fact('Rating', r.grade ?? 'Not available')),
        fact('Control path', r.control_path || r.ownership_issue || 'Unverified'),
        action(
          'View products',
          () => {
            el('inspection').close()
            changeView('products', 'lines', r)
          },
          'primary',
        ),
        action(
          'Analyze customer →',
          () => {
            el('inspection').close()
            choose(r)
          },
          'link',
        ),
      )
    }
    const branch = (r) => {
      const button = action('', () => focus(r), 'companyNode')
      button.append(
        node('small', r === root ? 'GROUP PARENT' : r.country || 'MEMBER'),
        node('strong', r.name),
      )
      buttons.set(r.party, button)
      const kids = children.get(r.party)
      const result = box('branch', button)
      if (kids.length) result.append(box('children', ...kids.map(branch)))
      return result
    }
    map.append(branch(root))
    if (unresolved.length)
      map.append(note(unresolved.length + ' additional members have no unique control path.'))
    panel.body.replaceChildren(
      box(
        'row center mapKey',
        badge(records.length + ' companies'),
        node('small', 'Parent controls subsidiary · select a company to inspect its path.'),
      ),
      box('graphLayout', map, info),
    )
    focus(records.find((r) => r.party === row.party) || root)
    buttons.get(row.party)?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  } catch (e) {
    panel.fail(e)
  }
}

const localMoney = (n, currency) =>
  n == null || !currency
    ? 'Unknown'
    : currency +
      ' ' +
      (n / 100).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
async function productHistory(row, kind) {
  const key = directories[kind][1].split(' ').at(-1)
  const id = row[key]
  const panel = startSheet(
    'Product history · ' + displayDate(value('day')),
    id + ' · ' + (row.name || 'Unresolved owner'),
  )
  try {
    let result, cols, lines, caption
    const matching = (field, v = id) => ['eq', '$' + field, v]
    if (kind === 'lines' || kind === 'accounts') {
      const accounts =
        kind === 'accounts'
          ? [id]
          : (
              await detailReport(queryView('accounts', 'account facility', { where: matching('facility') }))
            ).rows.map((a) => a.account)
      if (!accounts.length) throw Error('No servicing accounts matched this facility for the selected date.')
      result = await detailReport(
        queryView('postings', 'account booked event_type currency delta reversal seq', {
          where: ['in', '$account', ...accounts],
          order: ['-booked', '-seq'],
        }),
      )
      caption =
        accounts.length +
        ' servicing account' +
        (accounts.length === 1 ? '' : 's') +
        ' · Signed entries in original currencies'
      cols = ['Booked · UTC', 'Account', 'Entry', 'Transaction', 'Reverses entry', 'Amount']
      lines = result.rows.map((r) => [
        stampText(r.booked),
        r.account,
        String(r.seq),
        titleCase(r.event_type),
        r.reversal || '—',
        localMoney(r.delta, r.currency),
      ])
    } else if (kind === 'trades') {
      result = await detailReport(
        queryView('marks', 'trade valued recorded currency amount', {
          where: matching('trade'),
          order: ['-valued'],
        }),
      )
      caption = 'Valuation history · Original currencies'
      cols = ['Valuation date', 'Trade', 'Recorded · UTC', 'Mark']
      lines = result.rows.map((r) => [
        displayDate(r.valued),
        r.trade,
        stampText(r.recorded),
        localMoney(r.amount, r.currency),
      ])
    } else {
      result = await detailReport(
        queryView('guarantee_register', 'instrument start end recorded state status', {
          where: matching('instrument'),
          order: ['-recorded'],
        }),
      )
      caption = 'Guarantee register · Lifecycle as of the reporting date'
      cols = ['Guarantee', 'Start date', 'End date', 'State', 'Status', 'Recorded · UTC']
      lines = result.rows.map((r) => [
        r.instrument,
        displayDate(r.start),
        r.end === '9999-12-31' ? 'Open' : displayDate(r.end),
        titleCase(r.state),
        titleCase(r.status),
        stampText(r.recorded),
      ])
    }
    if (!panel.valid()) return
    panel.body.replaceChildren(
      box('row center', node('h3', caption, 'grow'), badge(lines.length + ' records')),
      note('Information through ' + stampText(result.summary.cutoff) + ' UTC'),
      lines.length ? tabulate(cols, lines) : blank('No history for the selected reporting period.'),
    )
    const observed = await call('operations', { release: value('release') })
    if (!panel.valid()) return
    const changes = observed.events.filter((e) => e.target === id && e.recorded <= result.summary.cutoff)
    if (changes.length)
      panel.body.append(
        node('h3', 'Recent changes'),
        ...changes.map((e) =>
          box(
            'event',
            node('b', eventTitle(e)),
            node(
              'small',
              e.event +
                ' · Recorded ' +
                stampText(e.recorded) +
                ' UTC · Effective ' +
                displayDate(e.effective),
            ),
          ),
        ),
      )
  } catch (e) {
    panel.fail(e)
  }
}
function showProvenance(d) {
  const summary = d.summary,
    dest = el('provenance')
  dest.hidden = !catalog?.can_monitor || !summary?.sources
  dest.replaceChildren()
  if (dest.hidden) return
  const defs = Object.values(summary.definitions || {})
  if (!defs.length && summary.definition) defs.push(summary.definition)
  const parts = Array.from(new Set(summary.sources.map(friendly)))
  if (summary.graph_version && !parts.includes('Knowledge graph')) parts.push('Knowledge graph')
  const evidence = node('details', '')
  evidence.append(node('summary', 'How Harbor calculated this result'))
  const body = box(
    'evidenceBody',
    fact('Report', titleCase(friendly(d.plan.source)), displayDate(summary.as_of)),
    fact(
      'Information through',
      stampText(summary.cutoff || summary.known_at) + ' UTC',
      { reconstructed: 'As known then', restated: 'Restated', issued: 'As issued', current: 'Current' }[
        summary.reporting
      ],
    ),
  )
  if (summary.graph_version)
    body.append(
      fact(
        'Graph release',
        summary.graph_version.slice(0, 12),
        'Membership · ' + displayDate(summary.membership_at || summary.as_of),
      ),
    )
  if (summary.binding)
    body.append(fact('Policy edition', summary.definition?.edition || String(summary.binding).slice(0, 12)))
  evidence.append(body)
  for (const def of defs) {
    if (!def?.formula && !def?.basis) continue
    evidence.append(
      box(
        'rule',
        node(
          'b',
          def.measure === 'gross' ? 'Gross exposure' : titleCase(def.measure || def.source || 'Calculation'),
        ),
        note(
          [
            def.formula?.replace(/\.$/, ''),
            def.basis &&
              'Basis · ' +
                (Array.isArray(def.basis)
                  ? def.basis.map((x) => x.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase()).join(', ')
                  : def.basis),
          ]
            .filter(Boolean)
            .join(' · '),
        ),
      ),
    )
  }
  if (summary.reporting !== 'issued' && summary.graph_version && d.rows.length === 1) {
    const r = d.rows[0]
    if (r.party && ['groups', 'parties'].includes(d.plan.source) && (r.root || d.plan.source === 'groups'))
      evidence.append(action('Explore ownership →', () => ownershipMap(r, d.plan.source), 'link'))
  }
  evidence.append(note('Use Explain on a row for its source records and supporting relationships.'))
  dest.append(
    box('row center sourceTags', node('b', 'Report inputs'), ...parts.map((x) => badge(x))),
    evidence,
  )
}
function linePlan(release, day) {
  return queryView('lines', 'facility root commitment_usd drawn_usd undrawn_usd', {
    release,
    as_of: day,
    reporting: 'reconstructed',
    order: ['facility'],
  })
}
function inputField(text, control) {
  const label = node('label', text)
  label.append(control)
  return label
}
async function compareReports(event) {
  const correction = event?.replaces ? event : null
  const panel = startSheet('Historical reporting', 'Compare credit facilities')
  try {
    const docs = (await call('documents')).documents.filter((d) => d.source === 'lines')
    if (!panel.valid()) return
    const selected = value('release')
    const closings = node('select', ''),
      baseline = node('select', ''),
      when = node('input', '')
    const dates = catalog.months.filter((d) => d < catalog.business_date)
    closings.append(...dates.map((d) => new Option(displayDate(d), d)))
    closings.value =
      (correction
        ? dates.find((d) => d >= correction.effective && d < correction.recorded.slice(0, 10))
        : dates.find((d) => d === value('day'))) || dates.at(-1)
    when.type = 'datetime-local'
    when.step = 1
    when.max = catalog.business_time.slice(0, 19)
    when.value = (correction?.recorded || catalog.business_time).slice(0, 19)
    const run = action('Compare', execute, 'primary'),
      area = box('comparisonArea')
    const hint = note('')
    const settings = box(
      'compareTools',
      inputField('Reporting date', closings),
      inputField('Original view', baseline),
      inputField('Restate using records through · UTC', when),
      run,
    )
    const resetBaseline = () => {
      baseline.replaceChildren(
        new Option('As known then', ''),
        ...docs
          .filter((d) => d.release === selected && d.as_of === closings.value)
          .map((d) => new Option('As issued · ' + displayDate(d.issued_at), d.document)),
      )
      when.min = closings.value + 'T00:00:00'
      resetComparison()
    }
    function resetComparison() {
      hint.textContent = baseline.value
        ? 'The original is an issued document. The restatement uses the same report and a later information cutoff.'
        : 'Both views use the current release. The reporting date stays fixed while the information cutoff changes.'
      area.replaceChildren()
    }
    closings.onchange = resetBaseline
    when.oninput = baseline.onchange = resetComparison
    resetBaseline()
    panel.body.replaceChildren(settings, hint, area)
    async function execute() {
      if (!when.value || !when.reportValidity() || !closings.value) return
      const cutoff = utcInput(when.value)
      if (cutoff.slice(0, 10) <= closings.value) {
        area.replaceChildren(blank('Choose a cutoff after the reporting date.'))
        return
      }
      const controls = [closings, baseline, when, run]
      controls.forEach((e) => (e.disabled = true))
      area.replaceChildren(loading('Checking both reports and their ownership records…'))
      try {
        const initial = baseline.value
          ? await readPages((await call('issued', { document: baseline.value })).ticket)
          : await detailReport(linePlan(selected, closings.value), true)
        const later = { ...initial.plan, reporting: 'restated', known_at: cutoff.slice(0, 10), cutoff }
        // Compare two independently authorized reports. Never use an archived
        // ticket to derive a follow-up under a different release.
        if (later.parent_ticket) throw Error('Choose a standalone report to compare.')
        const updated = await detailReport(later, true)
        if (!panel.valid()) return
        // Resolve names separately at each cutoff. Keep the issued identifiers intact.
        const resolve = async (report) => {
          const subjects = [...new Set(report.rows.map((r) => r.root).filter(Boolean))]
          if (!subjects.length || subjects.length > 500) return new Map()
          const { release, as_of } = report.plan
          const known = report.summary.cutoff
          const directory = await detailReport(
            queryView('parties', 'party name', {
              release,
              as_of,
              subjects,
              reporting: 'reconstructed',
              cutoff: known,
              known_at: known.slice(0, 10),
            }),
            true,
          )
          return new Map(directory.rows.map((r) => [r.party, r.name]))
        }
        const names = await Promise.allSettled([resolve(initial), resolve(updated)])
        if (panel.valid())
          showComparison(
            area,
            initial,
            updated,
            names.map((n) => n.value || new Map()),
          )
      } catch (e) {
        if (panel.valid()) area.replaceChildren(blank(e.message))
      } finally {
        controls.forEach((e) => (e.disabled = false))
      }
    }
    if (correction) await execute()
  } catch (e) {
    panel.fail(e)
  }
}
function showComparison(area, before, after, names) {
  const byId = (report) => {
    const items = new Map()
    for (const r of report.rows) {
      if (!r.facility || items.has(r.facility))
        throw Error('This report needs a unique facility identifier to compare the rows.')
      items.set(r.facility, r)
    }
    return items
  }
  const old = byId(before),
    current = byId(after)
  const ids = Array.from(new Set([...old.keys(), ...current.keys()]))
  const diff = ids.filter((id) =>
    Object.keys(before.plan.select).some((key) => old.get(id)?.[key] !== current.get(id)?.[key]),
  )
  const picker = node('select', '')
  for (const id of [...diff, ...ids.filter((id) => !diff.includes(id))])
    picker.add(new Option(id + (diff.includes(id) ? ' · changed' : ''), id))
  const cards = box('twin')
  const insight = box('outcome')
  function render() {
    const left = old.get(picker.value),
      right = current.get(picker.value)
    const columns = Object.keys(before.plan.select).filter((k) => k !== 'facility')
    const changed = columns.filter((k) => left?.[k] !== right?.[k])
    function card(title, row, report) {
      const side = box(
        'reportSide',
        node('div', title, 'eyebrow'),
        node('h3', displayDate(report.summary.as_of)),
        note('Known through ' + stampText(report.summary.cutoff) + ' UTC'),
        node(
          'small',
          report.summary.issued_version
            ? 'Issued document · ' + report.summary.issued_version.slice(0, 10)
            : 'Current release',
        ),
      )
      if (!row) {
        side.append(blank('No matching record in this report.'))
        return side
      }
      for (const key of columns) {
        const name = key === 'root' ? names[report === before ? 0 : 1].get(row[key]) : null
        const text = name
          ? name + ' (' + row[key] + ')'
          : key.endsWith('_usd')
            ? fmt(row[key])
            : String(row[key] ?? 'Unknown')
        side.append(
          box(
            'compareRow' + (changed.includes(key) ? ' difference' : ''),
            node('span', key === 'root' ? 'Group' : labels[key] || titleCase(key)),
            node('b', text),
          ),
        )
      }
      return side
    }
    cards.replaceChildren(
      card(before.summary.reporting === 'issued' ? 'As issued' : 'As known then', left, before),
      card('Restated', right, after),
    )
    insight.textContent =
      changed.includes('root') && left?.drawn_usd != null && left.drawn_usd === right?.drawn_usd
        ? 'The group changed. The drawn balance stayed at ' + fmt(right.drawn_usd) + '.'
        : !left || !right
          ? 'The facility appears in only one report.'
          : changed.length
            ? changed.length === 1
              ? 'One field changed.'
              : changed.length + ' fields changed.'
            : 'The selected facility is unchanged.'
  }
  picker.onchange = render
  area.replaceChildren(
    box(
      'row center',
      node('h3', diff.length + ' of ' + ids.length + ' facilities changed', 'grow'),
      inputField('Facility', picker),
    ),
    cards,
    insight,
  )
  if (before.summary.issued_version && before.summary.issued_version !== catalog.release_id)
    area.append(
      note(
        'The issued report is preserved from an earlier release. Group names come from dated directory lookups. Select As known then to run both views on the current release.',
      ),
    )
  if (ids.length) render()
  else area.replaceChildren(blank('Neither report returned a facility for this period.'))
}

// Bind evidence to the exact row returned by the semantic API, even if the model
// did not project a party identifier in the displayed columns.
function renderSupport(d) {
  const host = el('side')
  const support = Object.entries(d.support || {}).filter(([, v]) => Array.isArray(v) && v.length)
  const details = node('details', '')
  details.append(node('summary', 'Source records and query details'), node('pre', pretty(d)))
  const id = d.source_keys?.[1],
    source = d.plan?.source
  const heading = box('row center', node('h3', 'Supporting records', 'grow'))
  if (typeof id === 'string' && ['parties', 'groups'].includes(source) && d.coverage?.reporting !== 'issued')
    heading.append(
      action(
        'View ownership →',
        () => ownershipMap({ party: id, name: d.result.name || id }, 'evidence'),
        'link',
      ),
    )
  host.replaceChildren(heading)
  if (support.length)
    host.append(
      box(
        'evidenceBody',
        ...support.map(([kind, records]) => fact(titleCase(friendly(kind)), String(records.length))),
      ),
    )
  if (d.contributions) host.append(note(d.contributions.toLocaleString() + ' contributing records'))
  host.append(details)
}
