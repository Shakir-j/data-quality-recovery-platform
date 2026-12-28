import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { snapshot, filterRows, deliveries, scores } from '../preview/sample.mjs'
import { checkAvailability, setupAvailability } from '../preview/launch.mjs'

const read = path => readFileSync(new URL('../' + path, import.meta.url), 'utf8')

test('only reviewed static assets belong in the preview', () => {
  const files = readdirSync(new URL('../preview/', import.meta.url), {withFileTypes:true})
  assert.ok(files.every(file => file.isFile()))
  assert.deepEqual(files.map(file => file.name).sort(),
    ['index.html', 'launch.html', 'launch.mjs', 'mark.svg', 'preview.css', 'preview.mjs', 'sample.mjs'])
  assert.equal(read('preview/mark.svg'), read('frontend/public/mark.svg'))
  const html = read('preview/index.html')
  for (const [, path] of html.matchAll(/href="https:\/\/github.com\/Shakir-j\/data-quality-recovery-platform\/blob\/main\/([^"]+)"/g)) {
    assert.ok(read(path).length)
  }
})

test('approval changes only A4, preserving validation vs acceptance and the source', () => {
  const original = snapshot(false)
  const after = snapshot(true)
  assert.deepEqual(original.counts, {Accepted:18, Invalid:2, Duplicate:3, Conflict:1})
  assert.deepEqual(after.counts, {Accepted:19, Invalid:1, Duplicate:3, Conflict:1})
  assert.equal(original.passed, 22)
  assert.equal(after.passed, 23)
  assert.equal(original.rows[3].city, read('data/samples/repair-orders.csv').split(/\r?\n/)[4].split(',')[1])
  assert.equal(after.rows[3].city, 'Hyderabad')
  assert.deepEqual(original.rows.filter(r => r.number !== 4), after.rows.filter(r => r.number !== 4))
  assert.deepEqual(snapshot(false), original)
  assert.equal(filterRows(original.rows, 'Conflict', ' a2 ')[0].number, 5)
  assert.equal(filterRows(after.rows, 'Invalid', 'A4').length, 0)
  assert.equal(filterRows(original.rows, 'Duplicate', 'Chennai').length, 1)
})

test('incoming quality and field evidence match the four compatible CSV samples', () => {
  const medians = deliveries.map(d => {
    const lines = read(`data/samples/monitor-${d.file}.csv`).trim().split(/\r?\n/).slice(1)
    const rows = lines.map(line => line.split(','))
    const valid = rows.filter(([, region]) => region)
    assert.equal(rows.length, d.total)
    assert.equal(new Set(valid.map(([id]) => id)).size, d.accepted)
    assert.equal(valid.length - d.accepted, d.name === 'Drop' ? 12 : 0)
    const amounts = rows.map(r => Number(r[2])).sort((a,b) => a-b)
    return (amounts[d.total/2 - 1] + amounts[d.total/2])/2
  })
  assert.deepEqual(medians, [105,105,804.5,105])
  assert.deepEqual(deliveries.map(d => d.accepted/d.total), [1,1,.6,1])
})

test('displayed experiments match the published held-out results', () => {
  const document = read('docs/evaluation.md')
  for (const [set, rows] of Object.entries(scores)) {
    for (const [i, method] of ['global','contextual','forest'].entries()) {
      const line = document.split('\n').find(s => s.startsWith(`| ${set} · ${method} |`))
      assert.deepEqual(line.split('|').slice(2,5).map(Number), rows[i])
    }
  }
  const {calls, correct, n, abstain, cutoff} = JSON.parse(read('frontend/src/benchmark.json')).missing.test.methods.trees
  const html = read('preview/index.html')
  for (const value of [calls,correct,n,abstain,cutoff]) assert.ok(html.includes(value.toLocaleString('en-US')))
  for (const fraction of [correct/calls,calls/n]) assert.ok(html.includes((100*fraction).toFixed(2)+'%'))
})

const root = 'https://data-quality-recovery-platform.onrender.com/'
const health = root + 'api/v1/health/'

test('repair is primary and only the two health URLs are allowed for connections', () => {
  const index = read('preview/index.html')
  assert.match(index, /class="button primary" href="#repair".*Try a repair/)
  assert.match(index, /id="open-app" target="_blank" rel="noopener noreferrer" hidden/)
  assert.equal(index.match(/connect-src ([^;]+)/)[1], health + 'live ' + health + 'ready')
  assert.doesNotMatch(index, /(?:href|src)="[^"]*onrender\.com/)
  assert.doesNotMatch(read('preview/launch.mjs'), /location\s*[.=]|window\.open\(/)
})

test('legacy launcher takes visitors only to the optional demo section', () => {
  const legacy = read('preview/launch.html')
  assert.match(legacy, /content="0; url=\.\/#guide"/)
  assert.match(legacy, /href="\.\/#guide"/)
  assert.doesNotMatch(legacy, /onrender\.com|<script/)
  assert.match(read('preview/index.html'), /id="guide"/)
})

const flush = () => new Promise(resolve => setImmediate(resolve))

function availabilityPanel(t, reply) {
  t.mock.timers.enable({ apis:['Date','setTimeout','setInterval'], now:1000 })
  const requests = []
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    requests.push(url)
    return reply(url, options.signal)
  })
  const control = {hidden:true}
  const link = {hidden:true, removeAttribute(name) { delete this[name] }}
  const status = {}, timer = {}
  const elements = {'#control':control, '#open-app':link, '#timer':timer, '#status':status,
    '#elapsed':{}, progress:{}}
  const page = new EventTarget()
  setupAvailability({ownerDocument:new EventTarget(), querySelector:key => elements[key]}, page)
  return {control, link, timer, status, requests, page}
}

test('availability is opt-in and success only offers a temporary link', async t => {
  const {control, link, timer, requests} = availabilityPanel(t, url => Response.json({status:url.split('/').at(-1)}))
  assert.deepEqual(requests, [])
  assert.equal(link.href, undefined)
  await control.onclick()
  assert.deepEqual(requests, [health+'live',health+'ready'])
  assert.equal(link.hidden, false)
  assert.equal(link.href, root)
  assert.equal(timer.hidden, true)
  t.mock.timers.tick(60_000)
  assert.equal(link.hidden, true)
  assert.equal(link.href, undefined)
  assert.equal(requests.length, 2)
})

test('rechecking hides the link immediately and cancellation blocks late responses', async t => {
  let release
  const {control, link, timer, page} = availabilityPanel(t, url =>
    release === null ? new Promise(resolve => { release = resolve }) : Response.json({status:url.split('/').at(-1)}))
  await control.onclick()
  assert.equal(link.href, root)
  release = null
  const rechecking = control.onclick()
  assert.equal(link.hidden, true)
  assert.equal(timer.hidden, false)
  control.onclick()
  assert.equal(timer.hidden, true)
  release(Response.json({status:'live'}))
  await rechecking
  assert.equal(link.href, undefined)
  await control.onclick()
  assert.equal(link.href, root)
  page.dispatchEvent(new Event('pagehide'))
  assert.equal(link.href, undefined)
})

test('a suspended tab cannot open an expired link', async t => {
  const {control, link} = availabilityPanel(t, url => Response.json({status:url.split('/').at(-1)}))
  await control.onclick()
  t.mock.timers.setTime(62_000)
  const click = new Event('click', {cancelable:true})
  link.onclick(click)
  assert.ok(click.defaultPrevented)
  assert.equal(link.href, undefined)
})

function simulate(t, reply) {
  t.mock.timers.enable({ apis:['Date','setTimeout'], now:1000 })
  const stop = new AbortController()
  const requests = [], offers = [], messages = []
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    const path = url.slice(health.length)
    requests.push({url, options})
    return reply(path, requests.length, options.signal)
  })
  const done = checkAvailability(stop.signal, message => messages.push(message), url => offers.push(url))
  return {done, stop, requests, offers, messages}
}

test('502, HTML, malformed JSON, opaque, incorrect payloads and 503 cannot reveal the link', async t => {
  const failures = [
    new Response('bad gateway', {status:502}),
    new Response('<html>Waking up</html>', {headers:{'Content-Type':'text/html'}}),
    new Response('invalid', {headers:{'Content-Type':'application/json'}}),
    {type:'opaque', ok:true, status:200},
    Response.json({status:'ready'}),
    Response.json({status:'live', stale:true}),
    new Response('{"status":"live"}', {headers:{'Content-Type':'text/html'}}),
    Response.json({status:'live'}), Response.json({status:'ready'}, {status:503}),
    Response.json({status:'live'}), Response.json({status:'live'})
  ]
  const run = simulate(t, status => failures.shift() ?? Response.json({status}))
  for (const delay of [2,4,8,10,10,10,10,10,10]) {
    await flush()
    assert.deepEqual(run.offers, [])
    t.mock.timers.tick(delay * 1000)
  }
  await run.done
  assert.deepEqual(run.offers, [root])
  assert.deepEqual(run.requests.map(r => r.url), [...Array(7).fill(health+'live'),
    ...Array(3).fill([health+'live', health+'ready']).flat()])
  for (const {options} of run.requests) {
    assert.equal(options.credentials, 'omit')
    assert.equal(options.cache, 'no-store')
    assert.equal(options.mode, 'cors')
    assert.equal(options.redirect, 'error')
  }
})

test('individual timeout includes a stalled body and permits a fresh pair of checks', async t => {
  const run = simulate(t, (status, n, signal) => {
    if (n !== 2) return Response.json({status})
    const response = Response.json({status})
    response.json = () => new Promise((_, reject) => signal.addEventListener('abort', () => reject(signal.reason)))
    return response
  })
  await flush()
  t.mock.timers.tick(12000)
  await flush()
  assert.equal(run.requests[1].options.signal.aborted, true)
  assert.deepEqual(run.offers, [])
  t.mock.timers.tick(2000)
  await run.done
  assert.deepEqual(run.offers, [root])
  assert.equal(run.requests.length, 4)
})

test('unavailable backend stops at 120 seconds with bounded progressive backoff', async t => {
  const run = simulate(t, () => { throw new TypeError('network or CORS') })
  for (let second=0; second<120; second++) {
    await flush()
    t.mock.timers.tick(1000)
  }
  await run.done
  assert.equal(run.requests.length, 15)
  assert.match(run.messages.at(-1), /Retry/)
  assert.deepEqual(run.offers, [])
})

test('cancelling backoff clears future work', async t => {
  const run = simulate(t, () => new Response('', {status:502}))
  await flush()
  run.stop.abort()
  await run.done
  t.mock.timers.tick(120000)
  assert.equal(run.requests.length, 1)
  assert.deepEqual(run.offers, [])
})

test('cancelled checks cannot reveal the link even if a late success arrives', async t => {
  let release
  const run = simulate(t, status => status === 'live' ? Response.json({status}) :
    new Promise(resolve => { release = () => resolve(Response.json({status})) }))
  await flush()
  run.stop.abort()
  assert.equal(run.requests[1].options.signal.aborted, true)
  release()
  await run.done
  assert.deepEqual(run.offers, [])
})

test('a suspended tab cannot offer the link on stale readiness after the deadline', async t => {
  let resume
  const run = simulate(t, status => status === 'live' ? Response.json({status}) :
    new Promise(resolve => { resume = () => resolve(Response.json({status})) }))
  await flush()
  t.mock.timers.setTime(125000)
  resume()
  await run.done
  assert.deepEqual(run.offers, [])
  assert.match(run.messages.at(-1), /Retry/)
})
