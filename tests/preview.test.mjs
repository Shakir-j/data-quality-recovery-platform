import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { snapshot, filterRows, deliveries, scores } from '../preview/sample.mjs'

const read = path => readFileSync(new URL('../' + path, import.meta.url), 'utf8')

test('only the five static assets belong in the preview', () => {
  const files = readdirSync(new URL('../preview/', import.meta.url), {withFileTypes:true})
  assert.ok(files.every(file => file.isFile()))
  assert.deepEqual(files.map(file => file.name).sort(),
    ['index.html', 'mark.svg', 'preview.css', 'preview.mjs', 'sample.mjs'])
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
