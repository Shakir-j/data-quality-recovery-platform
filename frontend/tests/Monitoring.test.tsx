import { afterEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Datasets, Timeline } from '../src/Monitoring'
import { RuleCheck, Templates } from '../src/Templates'
import { NewImport } from '../src/Imports'

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

function api(...responses: object[]) {
  const fetch = vi.fn<typeof window.fetch>()
  for (const json of responses) fetch.mockResolvedValueOnce(Response.json(json))
  vi.stubGlobal('fetch',fetch)
  return fetch
}

test('named dataset creation trims the label and sends only the reviewed name', async () => {
  const fetch = api([], {id:'demo'})
  render(<Datasets />)
  await screen.findByText(/Create your first dataset/)
  fireEvent.change(screen.getByLabelText('Dataset name'), {target:{value:' Orders '}})
  fireEvent.click(screen.getByText('Create dataset'))
  expect(fetch.mock.calls[1]![1]?.body).toEqual('{"name":"Orders"}')
})

test('group selection travels with JSON upload', async () => {
  const fetch = api([{id:'demo',name:'Orders',count:1}],{id:'new'})
  render(<NewImport workspaceId="local" />)
  fireEvent.click(screen.getByText('Choose a dataset for monitoring'))
  fireEvent.change(await screen.findByLabelText('Dataset'),{target:{value:'demo'}})
  fireEvent.click(screen.getByText('JSON'))
  fireEvent.click(screen.getByText('Load synthetic JSON example'))
  fireEvent.click(screen.getByText('Upload & preview'))
  expect(fetch.mock.calls[1]![0]).toContain('dataset_id=demo')
})

const config = {business_key:[],columns:[{name:'amount',kind:'decimal',format:null}],comparisons:[]}
const rules = {name:'Orders',version:1,config}
test('template preview requires explicit application and blocks missing fields', async () => {
  const apply = vi.fn()
  api([rules],{label:'Orders',config,findings:[],sample:10})
  render(<RuleCheck path="/imports/demo" apply={apply} />)
  fireEvent.click(screen.getByText('Use a rule template'))
  fireEvent.change(await screen.findByLabelText('Rule template'),{target:{value:'0'}})
  const button = await screen.findByText('Apply rules to draft')
  expect(apply).not.toHaveBeenCalled()
  fireEvent.click(button)
  expect(apply).toHaveBeenCalledWith(config)
  cleanup()
  api({label:'Earlier',config:null,findings:[],sample:10})
  render(<RuleCheck path="/imports/demo" apply={apply} dataset="orders" />)
  await screen.findByText(/Headers differ/)
  expect(screen.queryByText('Apply rules to draft')).toBeNull()
})

test('template duplication preserves rules and starts a new name at v1', async () => {
  const fetch = api([rules],{version:1},[rules])
  render(<Templates />)
  fireEvent.click(await screen.findByText(/Orders · v1/))
  fireEvent.change(screen.getByLabelText('New copy name'),{target:{value:'New'}})
  fireEvent.click(screen.getByText('Duplicate'))
  await screen.findByRole('status')
  expect(JSON.parse(String(fetch.mock.calls[1]![1]?.body))).toEqual({...rules,format:'rules-v1',name:'New'})
})

test('portable baseline exports only source counters and comparison metadata', async () => {
  const counts = {total:60,accepted:36,invalid:12,duplicates:12,conflicts:0,missing:12,cells:180}
  const created_at = '2026-01-01T00:00:00Z'
  api({name:'Orders', items:[{id:'internal',filename:'private.csv',revision:2,created_at,contract:'digest',
    source:{...counts, records:[['private']]},current:{...counts,accepted:48,invalid:0},total:60}]})
  const capture = vi.spyOn(URL,'createObjectURL').mockReturnValue('blob:test')
  vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(() => {})
  render(<Timeline id="d" />)
  fireEvent.click(await screen.findByText('Export baseline'))
  const blob = capture.mock.calls[0]![0] as Blob
  expect(JSON.parse(await blob.text())).toEqual({format:'source-v1',name:'Orders',contract:'digest',created_at,source:counts})
})

test('history keeps source and corrected outcomes distinct, limits comparisons to earlier deliveries', async () => {
  const source = {total:50,accepted:40,invalid:10,duplicates:0,conflicts:0,missing:0,cells:50}
  const row = {source,current:source,revision:1,total:50,created_at:'2026-01-01T00:00:00Z',contract:'abc'}
  const fetch = api({name:'Orders',items:[{...row,id:'a',filename:'one.csv'},
    {...row,id:'b',filename:'two.csv',revision:2,current:{...source,accepted:50,invalid:0}}]},
    {prior:'a',changes:[],fields:[{name:'id',previous:{rows:512,distinct:512,missing:0,median:null,iqr:null,incompatible:0},
      current:{rows:513,distinct:'512+',missing:0,median:null,iqr:null,incompatible:0}}],findings:[],note:'Matched rules.'})
  render(<Timeline id="d" />)
  await screen.findByText('Matched rules.')
  expect(fetch.mock.calls[1]![0]).toBe('/api/v1/datasets/d/compare/b?baseline=a')
  expect(screen.getByText('Current R2')).toBeTruthy()
  fireEvent.click(screen.getByText(/Field profiles/))
  expect(screen.getByText('512 → 512+')).toBeTruthy()
  expect(screen.getByText(/more than 512 distinct values/)).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Completed delivery'),{target:{value:'a'}})
  await waitFor(() => expect(screen.queryByText('Matched rules.')).toBeNull())
  expect(screen.getByText(/Add another delivery/)).toBeTruthy()
})
