import { afterEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Repairs, ReviewChanges } from '../src/Repairs'
import { CorrectionHistory } from '../src/Corrections'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const context = { base: '/imports/demo', names: ['city'], revision: 1 }
const row = { original: 'Chennaii', value: 'Chennai', ordinal: 2, field: 'city', column: 0,
  token: 'proof', rule: 'c0.NOT_ALLOWED', method: 'spelling', evidence: 'One edit', remaining: [], similarity: 0.875 }
const page = { items: [row, {...row, ordinal: 3}, { ordinal: 4, previous: 'invalid', reason: 'Ambiguous' }],
  total: 3, limit: 200 }
const delta = { ordinal: 2, method: 'modified', previous: 'invalid', outcome: 'conflict', related_ordinal: 1,
  related_valid_from: 1, changes: [{column: 0, before: 'Chennaii', after: 'Hyderabad'}] }
const preview = { items: [delta], before: {invalid: 3, conflict: 0}, after: {invalid: 2, conflict: 1},
  preview_digest: 'checked', rules: {} }

function setup() {
  const fetch = vi.fn<typeof window.fetch>().mockResolvedValueOnce(Response.json(page))
  vi.stubGlobal('fetch', fetch)
  render(<Repairs {...context} unresolved={3} refresh={vi.fn()} />)
  fireEvent.click(screen.getByText('Review repair suggestions'))
  return fetch
}

test('choices start empty, dismissals survive group selection, edited preview can be discarded', async () => {
  const fetch = setup().mockResolvedValueOnce(Response.json(preview))
  expect((await screen.findByText('Preview selected (0)') as HTMLButtonElement).disabled).toBe(true)
  expect(screen.getByText(/Ambiguous/)).toBeTruthy()
  fireEvent.click(screen.getByText('Dismiss #3'))
  fireEvent.click(screen.getByText('Select group (1)'))
  fireEvent.change(screen.getByLabelText('Replacement for #2'), {target:{value:'Hyderabad'}})
  fireEvent.click(screen.getByText('Preview selected (1)'))
  expect(await screen.findByText(/Matches #1 at R1/)).toBeTruthy()
  expect(JSON.parse(String(fetch.mock.calls[1]![1]?.body))).toEqual({revision:1,
    edits:[{ordinal:2, column:0, token:'proof', value:'Hyderabad'}]})
  fireEvent.click(screen.getByText('Discard preview'))
  expect(fetch).toHaveBeenCalledTimes(2)
  expect(screen.getByText('Restore #3')).toBeTruthy()
})

test('the final revision offers no unavailable repair controls', () => {
  render(<Repairs {...context} revision={101} unresolved={1} refresh={vi.fn()} />)
  expect(screen.queryByText('Review repair suggestions')).toBeNull()
  expect(screen.getByText(/History is full/)).toBeTruthy()
})

test('bulk exclusion and uncertain retry reuse the exact approval', async () => {
  const fetch = setup().mockResolvedValueOnce(Response.json(preview)).mockRejectedValueOnce(new Error())
    .mockResolvedValueOnce(Response.json({revision:2}))
  fireEvent.click(await screen.findByText('Select group (2)'))
  fireEvent.click(screen.getByLabelText('Select #3'))
  fireEvent.click(screen.getByText('Preview selected (1)'))
  fireEvent.click(await screen.findByText('Approve 1 repair'))
  fireEvent.click(await screen.findByText('Retry approval'))
  await waitFor(() => expect(fetch).toHaveBeenCalledTimes(4))
  expect(fetch.mock.calls[2]![1]?.headers).toEqual(fetch.mock.calls[3]![1]?.headers)
  expect(fetch.mock.calls[2]![1]?.body).toEqual(fetch.mock.calls[3]![1]?.body)
  expect(JSON.parse(String(fetch.mock.calls[2]![1]?.body)).preview_digest).toBe('checked')
})

test('batch receipt loads changes on demand and requires a separate reversal approval', async () => {
  const fetch = vi.fn<typeof window.fetch>().mockResolvedValueOnce(Response.json([
    {revision:2, count:2, method:'category', approved_at:'2026-05-01T12:00:00Z'}]))
    .mockResolvedValueOnce(Response.json([delta, {...delta, ordinal:3}]))
    .mockResolvedValueOnce(Response.json(preview)).mockResolvedValueOnce(Response.json({revision:3}))
  vi.stubGlobal('fetch', fetch)
  const refresh = vi.fn()
  render(<CorrectionHistory {...context} revision={2} path="/imports/demo/corrections" refresh={refresh} />)
  fireEvent.click(await screen.findByText(/Revision 2/))
  expect(await screen.findByText(/#3 ·/)).toBeTruthy()
  fireEvent.click(screen.getByText('Preview reversal R2'))
  const button = await screen.findByText('Confirm reversal')
  expect(fetch).toHaveBeenCalledTimes(3)
  fireEvent.click(button)
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce())
  expect(JSON.parse(String(fetch.mock.calls[3]![1]?.body))).toEqual({revision:2, reverse:2, preview_digest:'checked'})
})

test('unsafe reversal reports its dependency and never enables approval', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(Response.json({error:{message:'Blocked by #13'}}, {status:409})))
  render(<ReviewChanges {...context} revision={3} reverse={2} refresh={vi.fn()} />)
  fireEvent.click(screen.getByText('Preview reversal R2'))
  expect((await screen.findByRole('alert')).textContent).toContain('Blocked by #13')
  expect(screen.queryByText('Confirm reversal')).toBeNull()
})
