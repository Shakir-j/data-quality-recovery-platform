import { afterEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { Analytics } from '../src/Analytics'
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
          {ordinal:8,field:'amount',value:'777',lower:0,upper:50,score:30,deviation:30}]}
      }}})).mockResolvedValueOnce(Response.json({fields:['D083','777']}))
  vi.stubGlobal('fetch',fetch)
  render(<Analytics base="/imports/x" names={['id','amount']} revision={4} accepted={100} />)
  fireEvent.click(await screen.findByRole('button',{name:'Run analysis'}))
  expect(await screen.findByRole('combobox',{name:'Detection method'})).toBeTruthy()
  fireEvent.click(screen.getByText('Record #8'))
  expect(await screen.findByText('"D083"')).toBeTruthy()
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
