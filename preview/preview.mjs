import { snapshot, outcomes, deliveries, scores, filterRows } from './sample.mjs'

const $ = selector => document.querySelector(selector)
const paths = {
  code: 'M7 7l-5 5 5 5m10-10 5 5-5 5M14 4l-4 16',
  external: 'M14 4h6v6M20 4L10 14M10 5H4v15h15v-6',
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  tool: 'M14 4a5 5 0 0 0-6 6L2 16a3 3 0 0 0 4 4l6-6a6 6 0 0 0 8-7l-4 4-4-4z',
  list: 'M8 5h13M8 12h13M8 19h13M3 5h.5M3 12h.5M3 19h.5',
  chart: 'M4 4v16h17M9 15v-4m5 4V5m5 10V8',
  book: 'M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14',
  reset: 'M4 10a8 8 0 1 1 1 7M4 4v6h6',
  arrow: 'M3 12h18m-6-6 6 6-6 6',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15 15l6 6',
  stack: 'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  pass: 'M3 5l9-3 9 3v6q0 7-9 11-9-4-9-11zM8 11l3 3 5-5',
  accept: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M8 12l3 3 5-6',
  review: 'M12 3L2 21h20zM12 10v4m0 3v.1'
}
const icon = name => `<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor"
  stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`
document.querySelectorAll('[data-icon]').forEach(el => { el.innerHTML = icon(el.dataset.icon) })

const percent = (n, total) => (100 * n / total).toFixed(1) + '%'
const filter = $('#filter')
const search = $('input')
const size = 6
let page = 0
let repaired = false
let batch
for (const status of outcomes) filter.add(new Option(status, status))

function records() {
  const matches = filterRows(batch.rows, filter.value, search.value)
  const start = page * size
  const end = Math.min(start + size, matches.length)
  $('tbody').innerHTML = matches.slice(start, end).map(row => `<tr>
    <td>#${row.number}</td><td>${row.id}</td><td>${row.city}</td><td>${row.amount.toFixed(2)}</td>
    <td><span class="pill ${row.status}">${row.status}</span></td><td>${row.reason}</td></tr>`).join('')
  $('#range').textContent = matches.length ? `${start+1}–${end} of ${matches.length} records` : 'No matches. Try another ID or outcome.'
  $('#back').disabled = !page
  $('#next').disabled = end === matches.length
}
function firstPage() {
  page = 0
  records()
}
function clearFilters() {
  search.value = filter.value = ''
  firstPage()
}
search.oninput = filter.onchange = firstPage
$('#back').onclick = () => { page--; records() }
$('#next').onclick = () => { page++; records() }

function overview() {
  batch = snapshot(repaired)
  const { counts, passed, rows } = batch
  const n = rows.length
  const metrics = [
    ['stack', 'Total records', n, 'Synthetic orders'],
    ['pass', 'Validation pass rate', percent(passed, n), `${passed} pass field rules`],
    ['accept', 'Acceptance rate', percent(counts.Accepted, n), `${counts.Accepted} unique and valid`],
    ['review', 'Needs review', counts.Invalid + counts.Conflict, 'Invalid or conflicting']
  ]
  $('#metrics').innerHTML = metrics.map(([key, label, value, caption]) => `<div>
    <span class="icon ${key}">${icon(key)}</span><div>${label}<strong>${value}</strong><small>${caption}</small></div></div>`).join('')
  $('#total').textContent = n
  let start = 0
  const slices = []
  $('#legend').innerHTML = outcomes.map(name => {
    const count = counts[name]
    const end = start + count / n * 360
    slices.push(`var(--${name}) ${start}deg ${end-1.6}deg, white ${end-1.6}deg ${end}deg`)
    start = end
    return `<button class="${name}" value="${name}"><span></span>${name}<b>${count}</b><small>${percent(count,n)}</small>›</button>`
  }).join('')
  $('.ring').style.background = `conic-gradient(${slices.join(',')})`
  $('#repairTitle').textContent = repaired ? 'Simulated repair applied' : 'Suggested repair'
  $('#preview').textContent = repaired ? 'Reverse repair' : 'Preview repair'
  clearFilters()
}
$('#legend').onclick = event => {
  const button = event.target.closest('button')
  if (!button) return
  filter.value = button.value
  search.value = ''
  firstPage()
  location.hash = 'records'
  filter.focus({preventScroll:true})
}

function setRepair(value, message) {
  repaired = value
  overview()
  $('#notice').textContent = message
}
const dialog = $('dialog')
$('#preview').onclick = () => {
  if (repaired) {
    setRepair(false, 'Reversed. Order A4 is invalid again. The original 18 accepted records remain.')
    return
  }
  const after = snapshot(true)
  $('#impact').textContent = `Accepted ${batch.counts.Accepted} → ${after.counts.Accepted} · Invalid ${batch.counts.Invalid} → ${after.counts.Invalid} · No new conflicts`
  dialog.returnValue = ''
  dialog.showModal()
}
dialog.onclose = () => {
  if (dialog.returnValue === 'apply') setRepair(true, 'A4 accepted. 19 of 24 orders are now accepted. The source stays unchanged.')
}

function selectDelivery(i) {
  const d = deliveries[i]
  document.querySelectorAll('#points button').forEach((b, j) => b.setAttribute('aria-pressed', i === j))
  $('#detail').innerHTML = `<b>${d.name} · ${d.accepted}/${d.total} accepted.</b> ${d.detail}`
  $('#detail').classList.toggle('warning', d.accepted < d.total)
}
const points = deliveries.map((d, i) => {
  const x = i / (deliveries.length - 1)
  const rate = 100 * d.accepted / d.total
  const y = 2 * (100 - rate)
  const point = document.createElement('button')
  point.style.left = x * 100 + '%'
  point.style.setProperty('--y', y + '%')
  point.innerHTML = `<b>${rate}%</b><span>${d.name}</span>`
  point.onclick = () => selectDelivery(i)
  $('#points').append(point)
  return `${300*x} ${y}`
})
const line = 'M' + points.join(' L')
$('#line').setAttribute('d', line)
$('#area').setAttribute('d', line + ' V100 H0 Z')

function evidence() {
  const index = $('#metric').selectedIndex
  const data = scores[$('#dataset').value]
  const labels = ['Global IQR', 'Contextual IQR', 'Isolation Forest']
  const definitions = ['Share of alerts that were injected.', 'Share of injections detected.', 'Harmonic mean of precision and recall.']
  $('#scores').innerHTML = labels.map((label, i) => {
    const score = data[i][index]
    return `<div>${label}<span><i style="width:${score * 100}%"></i></span><b>${score.toFixed(4)}</b></div>`
  }).join('') + `<small>${definitions[index]}</small>`
}
$('#metric').onchange = $('#dataset').onchange = evidence

function reset() {
  setRepair(false, '')
  selectDelivery(2)
  $('#dataset').selectedIndex = 0
  $('#metric').selectedIndex = 2
  evidence()
}
$('#reset').onclick = () => {
  reset()
  $('#notice').textContent = 'Demo reset to the original 24 orders.'
}
reset()

// Use native fragment links, including when opening a section directly on Pages.
const links = [...document.querySelectorAll('nav a')]
function highlight() {
  const atEnd = innerHeight + scrollY >= document.documentElement.scrollHeight - 2
  const current = atEnd ? links.at(-1) : links.findLast(a => $(a.hash).getBoundingClientRect().top <= $('header').offsetHeight + 30)
  links.forEach(a => a === (current || links[0]) ? a.setAttribute('aria-current','location') : a.removeAttribute('aria-current'))
}
addEventListener('scroll', highlight, { passive: true })
highlight()
