import { afterEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { Analytics, Overview } from '../src/Analytics'
import { History, ImportView, sampleFile } from '../src/Imports'

afterEach(() => {cleanup(); vi.unstubAllGlobals()})

test('demo formats exercise the same records and exceptional values', async () => {
  const csv = (await sampleFile(false).text()).split('\n')
  const json = JSON.parse(await sampleFile(true).text())
  expect(json.length).toBe(103)
  expect(json.map((item: object) => Object.values(item).join(','))).toEqual(csv.slice(1))
  expect(json[0].order_id).toBe('')
  expect(json[1]).toEqual(json[101])
  expect(json[102].amount).not.toBe(json[1].amount)
})

test('analysis uses the displayed revision for submission, evidence and record inspection', async () => {
  const fetch = vi.fn<typeof window.fetch>().mockResolvedValueOnce(Response.json({status:'available'}))
    .mockResolvedValueOnce(Response.json({status:'queued'}))
    .mockResolvedValueOnce(Response.json({status:'completed', report:{
      features:['amount'],excluded:['id'],method:'iqr',accepted:100,methods:{
        iqr:{flagged:1,scored:100,threshold:3,bands:[99,0,0,1],examples:[
          {ordinal:8,field:'amount',value:'777',lower:0,upper:50,score:30,deviation:30,reference_n:98}]}
      }}})).mockResolvedValueOnce(Response.json({fields:['D083','777']}))
  vi.stubGlobal('fetch',fetch)
  render(<Analytics base="/imports/x" names={['id','amount']} revision={4} accepted={100} />)
  fireEvent.click(await screen.findByRole('button',{name:'Run analysis'}))
  expect(await screen.findByRole('combobox',{name:'Detection method'})).toBeTruthy()
  fireEvent.click(screen.getByText('Record #8'))
  expect(await screen.findByText('"D083"')).toBeTruthy()
  expect(screen.getByText('amount is unusually high')).toBeTruthy()
  expect(screen.getByText(/98 observed values/)).toBeTruthy()
  expect(screen.getByText('Upper limit').nextElementSibling?.textContent).toBe('50')
  expect(fetch.mock.calls[1]![1]?.method).toEqual('POST')
  expect(fetch.mock.calls.every(([url]) => String(url).endsWith('revision=4'))).toBe(true)
})

test('low sample has no run action and explains eligibility', async () => {
  vi.stubGlobal('fetch',async () => Response.json({status:'available'}))
  render(<Analytics base="/imports/x" names={['amount']} revision={1} accepted={39}/>)
  expect(await screen.findByText(/needs 40 accepted/)).toBeTruthy()
  expect(screen.queryByRole('button',{name:'Run analysis'})).toBeNull()
})

test('dashboard excludes drafts and keeps totals stable when filtering', async () => {
  const item = {id:'x',filename:'orders.csv',status:'completed',total:100,processed:97,rejected:3,
    duplicates:2,conflicts:1,revision:4,processor:'reconciliation-v1',analysis_status:'completed',flagged:7}
  vi.stubGlobal('fetch',async () => Response.json({items:[item,{...item,id:'y',filename:'a.json',status:'preview'}],total:2}))
  render(<History workspaceId="space" revision={1} />)
  expect(await screen.findByText('94')).toBeTruthy()
  fireEvent.change(screen.getByRole('searchbox',{name:'Search imports'}),{target:{value:'.json'}})
  expect(screen.queryByText('orders.csv')).toBeNull()
  expect(screen.getByText('94')).toBeTruthy()
})

test('an inaccessible import has safe guidance and a route back', async () => {
  vi.stubGlobal('fetch', async () => Response.json({error:{message:'private name'}},{status:404}))
  render(<ImportView id="unavailable" />)
  expect((await screen.findByRole('alert')).textContent).toContain('current workspace')
  expect(screen.queryByText(/private name/)).toBeNull()
  expect(screen.getByRole('link').getAttribute('href')).toBe('#/dashboard')
})

test('workspace rates use rows, with partial scoring and retries counted separately', () => {
  const sample = {id:'a',filename:'orders.csv',created_at:'',byte_count:99,revision:2,attempt:1,
    processor:'reconciliation-v1',status:'completed' as const,checkpoint:90,processed:90,total:90,
    rejected:0,error:null,duplicates:3,conflicts:2}
  render(<Overview items={[{...sample,analysis_status:'completed',flagged:4},
    {...sample,id:'b',total:10,processed:5,rejected:5,checkpoint:10,attempt:2},
    {...sample,id:'c',status:'preview'}]} />)
  expect(screen.getByText('Validation pass rate').nextElementSibling?.textContent).toBe('95%')
  expect(screen.getByText('Total imports').nextElementSibling?.textContent).toBe('3')
  expect(screen.getByText('85')).toBeTruthy()
  expect(screen.getByText(/advisory flags/).textContent).toContain('4')
  expect(screen.getByText(/1 of 2 imports scored/)).toBeTruthy()
  expect(screen.getByText(/1 interrupted/)).toBeTruthy()
})

test('demo selection is explicit and switching formats clears it', async () => {
  const { NewImport } = await import('../src/Imports')
  render(<NewImport workspaceId="test"/>)
  fireEvent.click(screen.getByRole('button',{name:'Load synthetic CSV example'}))
  expect(screen.getByRole('status').textContent).toContain('order-review.csv')
  fireEvent.click(screen.getByRole('button',{name:'JSON'}))
  expect(screen.getByRole('status').textContent).toContain('own data')
  expect(screen.getByRole('button',{name:'Upload & preview'}).hasAttribute('disabled')).toBe(true)
})
