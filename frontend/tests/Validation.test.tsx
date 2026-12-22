import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { SchemaPanel } from '../src/SchemaPanel'
import { ValidationResults } from '../src/ValidationResults'

const suggestions = ['id', 'price', 'qty'].map(name => ({
  name, kind: 'string', examples: ['010', '011'], format: null, reason: 'Leading zeros',
}))
const review = { config: null, config_digest: null, frozen: false, suggestions, sample_size: 2, skipped: 0 }
const item = {
  id: 'sample', columns: ['price'], status: 'completed' as const, filename: 'sample.csv', byte_count: 100,
  total: 25, processed: 19, rejected: 6, checkpoint: 25, attempt: 1, error: null,
  created_at: '', fingerprint: '', preview: [],
}
const key = 'c0.MINIMUM'
const rule = { code: 'MINIMUM', columns: [0], message: 'Use a value ≥ 0.' }
const summary = { total: 25, valid: 19, invalid: 6, missing: [0], invalid_by_column: [6],
  pass_percent: 76, finding_count: 6, rules: { [key]: rule }, counts: { [key]: 6 } }
const row = { ordinal: 1, fields: ['-4.30'], outcome: 'invalid', empty_cells: 0 }
function transport() {
  const fetch = vi.fn<typeof window.fetch>()
  vi.stubGlobal('fetch', fetch)
  return fetch
}
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

function results(clean = false) {
  const fetch = transport().mockImplementation(async url => {
    const path = String(url)
    if (path.endsWith('/summary')) return Response.json(clean ?
      { ...summary, valid: 25, invalid: 0, rules: {}, counts: {}, finding_count: 0, pass_percent: 100 } : summary)
    if (path.includes('/export?')) return new Response('data')
    if (path.includes('/findings?')) return Response.json({ total: 6, items: [
      { ...row, ordinal: path.includes('offset=5') ? 6 : 1, issues: [key] },
    ] })
    if (path.endsWith('/results/1')) return Response.json({ ...row, issues: { [key]: rule } })
    if (path.includes('outcome=valid')) return Response.json({ total: 0, items: [] })
    if (path.includes('/results?')) return Response.json({ total: 25, items: [row] })
    throw Error('Unexpected request')
  })
  render(<ValidationResults item={item} />)
  return fetch
}

test('review types, edit decimal rules and submit only the saved digest', async () => {
  const started = vi.fn()
  const fetch = transport().mockResolvedValueOnce(Response.json(review))
    .mockImplementationOnce(async (_, init) => Response.json({
      config: JSON.parse(String(init?.body)).config, config_digest: 'abcd',
    })).mockResolvedValueOnce(Response.json({}, {status: 202}))
  render(<SchemaPanel path="/imports/demo" draft started={started} />)
  const type = await screen.findByLabelText('Type for price')
  fireEvent.change(type, {target:{value:'decimal'}})
  fireEvent.click(screen.getByLabelText('Required price'))
  fireEvent.click(screen.getByText('Rules for price'))
  fireEvent.change(screen.getByLabelText('Scale · decimal places'), {target:{value:'2'}})
  fireEvent.click(screen.getByText('Save & review schema'))
  await screen.findByText('Review schema')
  expect(JSON.parse(String(fetch.mock.calls[1]?.[1]?.body))).toMatchObject({ config_digest: null })
  expect(JSON.parse(String(fetch.mock.calls[1]?.[1]?.body)).config.columns[1])
    .toMatchObject({ kind: 'decimal', name: 'price', required: true, scale: 2 })
  expect(started).not.toHaveBeenCalled()
  fireEvent.click(screen.getByText('Confirm & start processing'))
  await waitFor(() => expect(started).toHaveBeenCalledOnce())
  expect(fetch.mock.calls[2]?.[0]).toBe('/api/v1/imports/demo/start?config_digest=abcd')
})

test('blocks incomplete cross rules and keeps the draft after an incompatible range', async () => {
  const fetch = transport().mockResolvedValueOnce(Response.json(review)).mockResolvedValueOnce(
    Response.json({ error: { message: 'Empty range' } }, { status: 422 }))
  render(<SchemaPanel path="/imports/demo" draft started={vi.fn()} />)
  fireEvent.click(await screen.findByText('Add comparison'))
  fireEvent.click(screen.getByText('Save & review schema'))
  expect((await screen.findByRole('alert')).textContent).toContain('Choose all')
  expect(fetch).toHaveBeenCalledTimes(1)
  fireEvent.click(screen.getByText('Remove rule'))
  fireEvent.click(screen.getByText('Save & review schema'))
  expect(await screen.findByText('Empty range')).toBeTruthy()
  expect(screen.queryByText('Confirm & start processing')).toBeNull()
})

test('frozen schema is read only', async () => {
  transport().mockResolvedValueOnce(Response.json({ frozen: true, config_digest: 'frozen',
    config: { columns: suggestions, comparisons: [] } }))
  render(<SchemaPanel path="/imports/demo" draft={false} started={vi.fn()} />)
  expect(await screen.findByText(/Confirmed schema/)).toBeTruthy()
  expect(screen.queryByText('Edit schema')).toBeNull()
})

test('summary, record filters and original fields are available for investigation', async () => {
  const fetch = results()
  expect(await screen.findByText('76%')).toBeTruthy()
  fireEvent.click(await screen.findByText('Inspect #1'))
  expect(await screen.findByText('Record 1 · invalid')).toBeTruthy()
  expect(screen.getByText('"-4.30"')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Filter records'), {target:{value:'invalid'}})
  await waitFor(() => expect(fetch.mock.calls.some(([url]) => String(url).includes('outcome=invalid'))).toBe(true))
  fireEvent.change(screen.getByLabelText('Filter records'), {target:{value:'valid'}})
  expect(await screen.findByText('No records match this filter.')).toBeTruthy()
})

test('findings show reasons and page by affected record, resetting on rule change', async () => {
  const fetch = results()
  fireEvent.click(await screen.findByText('Record 1 · 1 finding'))
  expect(await screen.findByText('Use a value ≥ 0.')).toBeTruthy()
  fireEvent.click(screen.getAllByText('Next')[0]!)
  await screen.findByText('Record 6 · 1 finding')
  fireEvent.change(screen.getByLabelText('Filter findings'), {target:{value:key}})
  await screen.findByText('Record 1 · 1 finding')
  expect(fetch.mock.calls.some(([url]) => String(url).includes('offset=0&rule=c0.MINIMUM'))).toBe(true)
})

test('clean results and all three download links', async () => {
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:test')
  const fetch = results(true)
  expect(await screen.findByText(/No findings/)).toBeTruthy()
  for (const [i, label] of ['Valid CSV', 'Invalid CSV', 'Findings JSON'].entries()) {
    fireEvent.click(screen.getByText(label))
    await waitFor(() => expect(click).toHaveBeenCalledTimes(i+1))
  }
  expect(fetch.mock.calls.filter(([path]) => String(path).includes('/export?'))).toHaveLength(3)
})

test('loading and failed summary do not show false success', async () => {
  transport().mockResolvedValueOnce(new Response(null, {status:503}))
  render(<ValidationResults item={item} />)
  expect(screen.getByRole('status')).toBeTruthy()
  expect(await screen.findByText('Try again')).toBeTruthy()
  expect(screen.queryByText(/No findings/)).toBeNull()
})

test('inferred Decimal keeps minimum 1 through Integer, saved review and confirmation', async () => {
  const started = vi.fn()
  const fetch = transport().mockResolvedValueOnce(Response.json({ ...review, suggestions: [
    { name: 'quantity', kind: 'decimal', examples: ['2', '-1', '1.5'], format: null, reason: '' },
  ] })).mockImplementationOnce(async (_, init) => Response.json({
    config: JSON.parse(String(init?.body)).config, config_digest: 'confirmed',
  })).mockResolvedValueOnce(Response.json({}, {status: 202}))
  render(<SchemaPanel path="/imports/demo" draft started={started} />)
  const type = await screen.findByLabelText('Type for quantity') as HTMLSelectElement
  expect(type.value).toBe('decimal')
  fireEvent.click(screen.getByText('Rules for quantity'))
  fireEvent.change(screen.getByLabelText('Minimum'), {target:{value:'1'}})
  fireEvent.change(type, {target:{value:'integer'}})
  expect((screen.getByLabelText('Minimum') as HTMLInputElement).value).toBe('1')
  fireEvent.click(screen.getByText('Rules for quantity'))
  expect(screen.getByText(/Minimum ≥ 1/)).toBeTruthy()
  fireEvent.click(screen.getByText('Save & review schema'))
  await screen.findByText('Review schema')
  await waitFor(() => expect(document.activeElement).toBe(screen.getByText('Review schema')))
  expect(screen.getByText(/Minimum ≥ 1/)).toBeTruthy()
  expect(JSON.parse(String(fetch.mock.calls[1]?.[1]?.body)).config.columns[0])
    .toMatchObject({kind:'integer', minimum:'1'})
  fireEvent.click(screen.getByText('Confirm & start processing'))
  await waitFor(() => expect(started).toHaveBeenCalledOnce())
  expect(fetch.mock.calls[2]?.[0]).toBe('/api/v1/imports/demo/start?config_digest=confirmed')
})

async function editSaved(columns: object[], comparisons: object[] = []) {
  const fetch = transport().mockResolvedValueOnce(Response.json({
    ...review, config: {columns, comparisons}, config_digest: 'saved',
    suggestions: columns.map(c => ({...c, examples: [], reason: ''})),
  })).mockImplementationOnce(async (_, init) => Response.json({
    config: JSON.parse(String(init?.body)).config, config_digest: 'updated',
  }))
  render(<SchemaPanel path="/imports/demo" draft started={vi.fn()} />)
  fireEvent.click(await screen.findByText('Edit schema'))
  return fetch
}

test('numeric changes preserve exact bounds, exclusivity and common settings', async () => {
  const column = {name:'units', kind:'integer', minimum:'-1', exclude_min:true,
    maximum:'9007199254740993', required:true, trim:true, markers:['NA']}
  const fetch = await editSaved([column])
  fireEvent.change(screen.getByLabelText('Type for units'), {target:{value:'decimal'}})
  fireEvent.click(screen.getByText('Save & review schema'))
  await screen.findByText('Review schema')
  expect(JSON.parse(String(fetch.mock.calls[1]?.[1]?.body)).config.columns[0])
    .toMatchObject({...column, kind:'decimal'})
})

test('fractional bounds and decimal-only settings are reported, integral notation is exact', async () => {
  const fetch = await editSaved([{name:'amount', kind:'decimal', minimum:'1.5', exclude_min:true,
    maximum:'9007199254740993.00', exclude_max:true, precision:20, scale:2}])
  fireEvent.change(screen.getByLabelText('Type for amount'), {target:{value:'integer'}})
  expect(screen.getByRole('status').textContent).toContain('exclusive minimum 1.5')
  expect(screen.getByRole('status').textContent).toContain('precision 20, scale 2')
  fireEvent.click(screen.getByText('Save & review schema'))
  await screen.findByText('Review schema')
  expect(screen.getByRole('status').textContent).toContain('minimum 1.5')
  expect(JSON.parse(String(fetch.mock.calls[1]?.[1]?.body)).config.columns[0])
    .toEqual({name:'amount',kind:'integer',format:null,maximum:'9007199254740993',exclude_max:true})
})

test('incompatible comparison stays editable and blocks saving until repaired', async () => {
  const fetch = await editSaved([{name:'a',kind:'integer'}, {name:'b',kind:'decimal'}],
    [{op:'ge',columns:[0,1]}])
  fireEvent.change(screen.getByLabelText('Type for a'), {target:{value:'string'}})
  expect(screen.getByText(/Edit or remove this comparison/)).toBeTruthy()
  expect(screen.getAllByRole('alert')).toHaveLength(1)
  const save = screen.getByText('Save & review schema') as HTMLButtonElement
  expect(save.disabled).toBe(true)
  expect(fetch).toHaveBeenCalledTimes(1)
  fireEvent.change(screen.getByLabelText('Type for a'), {target:{value:'decimal'}})
  expect(save.disabled).toBe(false)
  fireEvent.click(save)
  await screen.findByText('Review schema')
  expect(screen.getByText('a ≥ b')).toBeTruthy()
})

test('string lists and temporal bounds never silently become numeric rules', async () => {
  const fetch = await editSaved([{name:'key',kind:'string',allowed:['01'],format:'digits',min_length:2},
    {name:'day',kind:'date',format:'YYYY-MM-DD',minimum:'2024-02-01'}])
  for (const field of ['key','day'])
    fireEvent.change(screen.getByLabelText('Type for '+field), {target:{value:'integer'}})
  fireEvent.click(screen.getByText('Save & review schema'))
  await screen.findByText('Review schema')
  expect(screen.getByText(/allowed values and case matching/)).toBeTruthy()
  expect(screen.getByText(/minimum 2024-02-01/)).toBeTruthy()
  expect(JSON.parse(String(fetch.mock.calls[1]?.[1]?.body)).config.columns)
    .toEqual(['key','day'].map(name => ({name,kind:'integer',format:null})))
})

test('integer switch flags empty exclusive intervals and lets users repair them', async () => {
  await editSaved([{name:'x',kind:'decimal',minimum:'1',maximum:'2',exclude_min:true,exclude_max:true}])
  fireEvent.change(screen.getByLabelText('Type for x'), {target:{value:'integer'}})
  expect(screen.getByRole('alert').textContent).toContain('no integer')
  fireEvent.click(screen.getByLabelText('Exclusive maximum'))
  expect(screen.queryByRole('alert')).toBeNull()
})

test.each([false, true])('manual order key keeps the separate Required preference (%s)', async explicit => {
  const fetch = transport().mockResolvedValueOnce(Response.json({...review, reconciliation:true,
    suggestions: ['order_id','region','amount'].map(name => ({name, kind: name === 'amount' ? 'decimal' : 'string',
      examples:[], format:null, reason:''}))}))
    .mockImplementationOnce(async (_, init) => Response.json({
      config: JSON.parse(String(init?.body)).config, config_digest:'saved',
    }))
  render(<SchemaPanel path="/imports/orders" draft started={vi.fn()} />)
  const required = await screen.findByLabelText('Required order_id') as HTMLInputElement
  if (explicit) fireEvent.click(required)
  fireEvent.click(screen.getByText('Choose business key columns'))
  const key = screen.getByLabelText('Key order_id')
  fireEvent.click(key)
  expect(required.checked && required.disabled).toBe(true)
  expect(screen.getByText(explicit ? /Required even if removed/ : /Required automatically/)).toBeTruthy()
  fireEvent.click(key)
  expect(required.disabled).toBe(false)
  expect(required.checked).toBe(explicit)
  fireEvent.click(key)
  fireEvent.click(screen.getByLabelText('Required region'))
  fireEvent.click(screen.getByLabelText('Required amount'))
  fireEvent.click(screen.getByText('Rules for amount'))
  fireEvent.change(screen.getByLabelText('Minimum'), {target:{value:'0'}})
  fireEvent.click(screen.getByText('Save & review schema'))
  await screen.findByText('Review schema')
  const config = JSON.parse(String(fetch.mock.calls[1]![1]?.body)).config
  expect(config.business_key).toEqual([0])
  expect(config.columns[0].required ?? false).toBe(explicit)
  expect(config.columns[1].required).toBe(true)
  expect(config.columns[2]).toMatchObject({kind:'decimal', required:true, minimum:'0', exclude_min:false})
})

test('identity selection submits header indices and reports mandatory fields on review', async () => {
  const fetch = transport().mockResolvedValueOnce(Response.json({...review, reconciliation:true}))
    .mockImplementationOnce(async (_, init) => Response.json({
      config: JSON.parse(String(init?.body)).config, config_digest:'saved',
    }))
  render(<SchemaPanel path="/imports/demo" draft started={vi.fn()} />)
  await screen.findByText('Full record · exact duplicates only')
  fireEvent.click(screen.getByText('Choose business key columns'))
  fireEvent.click(screen.getByLabelText('Key qty'))
  fireEvent.click(screen.getByLabelText('Key id'))
  expect((screen.getByLabelText('Required id') as HTMLInputElement).disabled).toBe(true)
  expect(screen.getByText('Business key · id + qty')).toBeTruthy()
  fireEvent.click(screen.getByText('Use full record'))
  expect((screen.getByLabelText('Required id') as HTMLInputElement).checked).toBe(false)
  fireEvent.click(screen.getByLabelText('Key id'))
  fireEvent.click(screen.getByText('Save & review schema'))
  await screen.findByText('Review schema')
  expect(screen.getByText('Business key · id')).toBeTruthy()
  expect(JSON.parse(String(fetch.mock.calls[1]?.[1]?.body)).config.business_key).toEqual([0])
})

test.each(['duplicate','conflict'])('inspect %s and navigate to earliest accepted row', async outcome => {
  const linked = {ordinal:2, outcome, fields:[outcome === 'conflict' ? '900' : '700.0'],
    related_ordinal:1, related_valid_from:1, empty_cells:0}
  const fetch = transport().mockImplementation(async url => {
    const path = String(url)
    if (path.endsWith('/summary')) return Response.json({...summary, accepted:1, total:2, valid:2,
      duplicate:Number(outcome === 'duplicate'), conflict:Number(outcome === 'conflict'), invalid:0,
      accepted_percent:50, pass_percent:100, invalid_percent:0, duplicate_percent:0, conflict_percent:0,
      rules:{}, counts:{}, finding_count:0})
    if (path.includes('/results?')) return Response.json({total:1, items:[linked]})
    if (path.endsWith('/results/2')) return Response.json({...linked, original:['700.00'], issues:{},
      reason:outcome === 'conflict' ? 'KEY_CONFLICT' : 'EXACT_MATCH',
      differences:outcome === 'conflict' ? [0] : []})
    if (path.endsWith('/results/1')) return Response.json({ordinal:1, outcome:'accepted', fields:['700.00'], issues:{}})
    throw Error('Unexpected request')
  })
  render(<ValidationResults item={item} />)
  await screen.findByText('Reconciliation summary')
  fireEvent.change(screen.getByLabelText('Filter records'), {target:{value:outcome}})
  await waitFor(() => expect(fetch.mock.calls.some(([url]) => String(url).includes('outcome='+outcome))).toBe(true))
  fireEvent.click(await screen.findByText('Inspect #2'))
  await screen.findByText('Open accepted record #1')
  expect(!!screen.queryByText('Different')).toBe(outcome === 'conflict')
  expect(screen.getByText('Reconciliation JSON')).toBeTruthy()
  fireEvent.click(screen.getByText('Open accepted record #1'))
  await screen.findByText('Record 1 · accepted')
})

test('editing requires a preview and deliberate approval, with a stable retry key', async () => {
  const refresh = vi.fn()
  const fetch = transport().mockImplementation(async (url, init) => {
    const path = String(url)
    if (path.includes('/summary?revision=1')) return Response.json({...summary, accepted: 19, duplicate:0,
      conflict:0, accepted_percent:76, duplicate_percent:0, conflict_percent:0, invalid_percent:24})
    if (path.includes('/findings?')) return Response.json({items: [], total: 0})
    if (path.includes('/results?')) return Response.json({items:[row], total:1})
    if (path.includes('/results/1?')) return Response.json({...row, editable:true, revision:1, issues:{[key]:rule}})
    if (path.endsWith('/preview')) return Response.json({before:row.fields, after:['4.30'], outcome:'accepted',
      previous:'invalid', issues:{}, preview_digest:'digest'})
    if (path.endsWith('/approve')) {
      expect(JSON.parse(String(init?.body)).preview_digest).toBe('digest')
      if (fetch.mock.calls.filter(([u]) => String(u).endsWith('approve')).length === 1) throw Error('offline')
      return Response.json({revision:2})
    }
    throw Error('Unexpected request')
  })
  render(<ValidationResults item={{...item, revision:1}} refresh={refresh} />)
  fireEvent.click(await screen.findByText('Inspect #1'))
  for (const discard of [true, false]) {
    fireEvent.click(await screen.findByText('Correct record'))
    fireEvent.click(screen.getByLabelText('Change price'))
    fireEvent.change(screen.getByLabelText('Replacement for price'), {target:{value:'4.30'}})
    fireEvent.click(screen.getByText('Preview correction'))
    await screen.findByText('invalid → accepted')
    expect(refresh).not.toHaveBeenCalled()
    if (discard) fireEvent.click(screen.getByText('Discard'))
  }
  fireEvent.click(screen.getByText('Approve correction'))
  fireEvent.click(await screen.findByText('Retry approval'))
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1))
  const keys = fetch.mock.calls.filter(([u]) => String(u).endsWith('approve'))
    .map(([,init]) => new Headers(init?.headers).get('Idempotency-Key'))
  expect(keys[0]).toBeTruthy()
  expect(keys).toEqual([keys[0],keys[0]])
})
