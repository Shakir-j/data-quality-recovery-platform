import { afterEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { SchemaPanel } from '../src/SchemaPanel'
import { Findings, Timeline } from '../src/Monitoring'
import { Repairs } from '../src/Repairs'
import { Operations } from '../src/Operations'
import type { ImportItem } from '../src/api'

afterEach(()=>{cleanup();vi.unstubAllGlobals()})
function respond(...payloads: object[]) {
  const fetch = vi.fn()
  payloads.forEach(p=>fetch.mockResolvedValueOnce(Response.json(p)))
  vi.stubGlobal('fetch',fetch)
  return fetch
}

const column = {name:'id',kind:'string',format:null}
const config = {business_key:[0],columns:[column],comparisons:[]}
const inferred = {config:null,frozen:false,reconciliation:true,sample_size:2,skipped:0,
  compatible:[{label:'Orders · v1',digest:'exact'}],suggestions:[{...column,examples:['A'],reason:''}]}

test('an unapplied template and all-optional review require affirmative consent',async()=>{
  const start = vi.fn()
  const fetch = respond(inferred,{config:{...config,business_key:[]},config_digest:'custom'},{})
  render(<SchemaPanel path="/imports/demo" draft started={start}/>)
  expect(await screen.findByText('Inferred defaults')).toBeTruthy()
  fireEvent.click(screen.getByText('Save & review schema'))
  const submit = await screen.findByText('Confirm & start processing') as HTMLButtonElement
  expect(submit.disabled).toBe(true)
  expect(screen.getByText(/All fields are optional/)).toBeTruthy()
  expect(screen.getByText(/No compatible template matches/)).toBeTruthy()
  fireEvent.submit(submit.closest('form')!)
  expect(fetch).toHaveBeenCalledTimes(2)
  fireEvent.click(screen.getByLabelText('Use these settings intentionally'))
  expect(submit.disabled).toBe(false)
})

test('copy is explicit and key-derived presence does not overwrite a standalone flag', async()=>{
  respond(inferred,[{name:'Orders',version:1,config}],{label:'Orders · v1',config,findings:[],sample:2})
  render(<SchemaPanel path="/imports/demo" draft started={()=>{}}/>)
  fireEvent.click(await screen.findByText('Use a rule template'))
  fireEvent.change(await screen.findByLabelText('Rule template'),{target:{value:'0'}})
  const apply = await screen.findByText('Apply rules to draft')
  const required = screen.getByLabelText('Required id') as HTMLInputElement
  expect(required.checked).toBe(false)
  fireEvent.click(apply)
  expect(screen.getByText('Copied from Orders · v1')).toBeTruthy()
  expect(required.checked && required.disabled).toBe(true)
  fireEvent.click(screen.getByLabelText('Key id'))
  expect(required.checked || required.disabled).toBe(false)
  expect(screen.getByText(/Copied from Orders · v1 · Modified/)).toBeTruthy()
  fireEvent.click(required)
  fireEvent.click(screen.getByLabelText('Key id'))
  fireEvent.click(screen.getByLabelText('Key id'))
  expect(required.checked).toBe(true)
})

test('record lookup, paging, filters and closing suggestions retain edits and preview the whole selection', async()=>{
  const row = {ordinal:3,field:'city',column:0,method:'spelling',original:'ABC',value:'Abc',remaining:[],
    rule:'c0',issue:'Spelling',token:'proof'}
  const page = {items:[row],limit:1,total:2}
  const second = {...page,items:[{...row,ordinal:900}]}
  const fetch = respond(page,second,page,{items:[],before:{},after:{},rules:{}})
  render(<Repairs base="/imports/demo" revision={1} unresolved={2} names={['city']} refresh={()=>{}}/>)
  fireEvent.click(screen.getByText('Review repair suggestions'))
  fireEvent.click(await screen.findByLabelText('Select #3'))
  fireEvent.change(screen.getByLabelText('Replacement for #3'),{target:{value:'ABC2'}})
  fireEvent.click(screen.getByText('Next'))
  await screen.findByLabelText('Select #900')
  fireEvent.change(screen.getByLabelText('Review state'),{target:{value:'Selected'}})
  expect(screen.queryByLabelText('Select #900')).toBeNull()
  fireEvent.change(screen.getByLabelText('Record number'),{target:{value:'3'}})
  fireEvent.click(screen.getByText('Find across pages'))
  await screen.findByLabelText('Select #3')
  expect(fetch.mock.calls[2]![0]).toContain('ordinal=3')
  fireEvent.click(screen.getByText('Close suggestions'))
  fireEvent.click(screen.getByText('Review repair suggestions'))
  expect((screen.getByLabelText('Replacement for #3') as HTMLTextAreaElement).value).toBe('ABC2')
  fireEvent.click(screen.getByText('Preview selected (1)'))
  expect(JSON.parse(fetch.mock.calls[3]![1].body).edits[0].value).toBe('ABC2')
  await screen.findByText('Discard preview')
})

test('trend gaps break lines and neutral shift evidence stays separate from recovery',async()=>{
  const source = {total:50,accepted:45,invalid:5,missing:0,duplicates:0,conflicts:0,cells:150}
  const items = ['x','y','x'].map((contract,i)=>({id:String(i),filename:'sample'+i,created_at:'2026-12-23',
    source,contract,revision:1,total:50}))
  respond({name:'Runs',items},{prior:'0',note:'OK',findings:[],fields:[],changes:[
    {name:'Accepted %',previous:80,current:90,delta:10,relative:12.5}]})
  render(<Timeline id="runs"/>)
  await screen.findByText(/Acceptance recovery/)
  const chart = await screen.findByRole('img',{name:/Acceptance/})
  expect(chart.querySelectorAll('line').length).toBe(0)
  expect(chart.querySelectorAll('circle').length).toBe(2)
  fireEvent.change(screen.getByLabelText('Source trend'),{target:{value:'5'}})
  expect(screen.getByText('2 · Gap')).toBeTruthy()
  const common = {field:'mass',source:'Observed',severity:'warning',previous:'1',current:'2',action:'Inspect'}
  render(<Findings items={[{...common,explanation:'Median shift exceeds 1'},{...common,explanation:'Missing up 10 points'}]}/>)
  expect(screen.getByText(/Distribution shifts · warning/)).toBeTruthy()
  expect(screen.getByText(/Quality deterioration/)).toBeTruthy()
})

test('reachable API and database do not imply a recent worker signal',()=>{
  const items = [{status:'running',attempt:2},{status:'interrupted',attempt:3}] as ImportItem[]
  render(<Operations full items={items} service={{worker:'stale'}}/>)
  expect(screen.getByText('Worker signal stale')).toBeTruthy()
  expect(screen.getByText('Retries').nextElementSibling?.textContent).toBe('3')
  expect(within(screen.getByRole('status')).getByText(/Avoid resubmitting/)).toBeTruthy()
  expect(screen.queryByText(/P95/)).toBeNull()
})
