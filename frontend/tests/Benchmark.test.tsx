import { afterEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { Benchmark } from '../src/Benchmark'
import { Repairs } from '../src/Repairs'
import evidence from '../src/benchmark.json'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

test('offline evidence uses frozen results and keeps workspace data separate', () => {
  const fetch = vi.fn()
  vi.stubGlobal('fetch',fetch)
  render(<Benchmark />)
  fireEvent.click(screen.getByText(/Benchmark evidence/))
  expect(screen.getByText(/do not measure your uploads/)).toBeTruthy()
  expect(screen.getByText('1,520 / 1,526')).toBeTruthy()
  const region = screen.getByRole('region', {name:'Anomaly method comparison'})
  expect(within(region).getByText('46 / 49')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Benchmark dataset'), {target:{value:'energy'}})
  expect(within(region).getByText('17 / 77')).toBeTruthy()
  expect(screen.getByText(/no verified error labels/)).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Benchmark dataset'), {target:{value:'parcels'}})
  expect(screen.getByText(/known clean/)).toBeTruthy()
  expect(fetch).not.toHaveBeenCalled()
  expect(evidence.missing.eligible).toBe(true)
  expect(evidence.anomaly.eligible).toBe(false)
})

test('different ML alternatives stay separate and suggestions require selection', async () => {
  const row = { ordinal:1, original:'', value:'SEKER', field:'variety', method:'bean-trees-v1',
    risk:'ML-assisted · demo only', evidence:'Next candidate: SIRA.', column:0, remaining:[] }
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue(Response.json({total:2,limit:200,
    items:[row,{...row,ordinal:2,evidence:'Next candidate: HOROZ.'}]})))
  render(<Repairs base="/imports/test" revision={1} names={['variety']} unresolved={2} refresh={vi.fn()}/>)
  fireEvent.click(screen.getByText('Review repair suggestions'))
  expect(await screen.findByText(/Next candidate: SIRA/)).toBeTruthy()
  expect(screen.getByText(/Next candidate: HOROZ/)).toBeTruthy()
  expect(screen.getAllByText(/ML-assisted/)).toHaveLength(2)
  expect(screen.queryByText(/Select group/)).toBeNull()
  expect((screen.getByText('Preview selected (0)') as HTMLButtonElement).disabled).toBe(true)
})

test('offline charts keep the population as the full scale across measures', () => {
  render(<Benchmark expanded/>)
  fireEvent.change(screen.getByLabelText('Repair measure'), {target:{value:'incorrect'}})
  const bars = document.querySelectorAll<HTMLElement>('.ranking i')
  expect(parseFloat(bars[1]!.style.width)).toBeCloseTo(600/2475)
  fireEvent.change(screen.getByLabelText('Alert measure'), {target:{value:'untouched_alerts'}})
  fireEvent.change(screen.getByLabelText('Benchmark dataset'), {target:{value:'energy'}})
  expect(parseFloat(bars[3]!.style.width)).toBeCloseTo(120900/3853)
})
