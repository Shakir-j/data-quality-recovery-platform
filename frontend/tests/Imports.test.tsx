import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { History, ImportView, NewImport } from '../src/Imports'

const file = new File(['id,note\n001,"a,b"'], 'demo.csv', { type: 'text/csv' })
const draft = {
  id: '28ca0f54-5a91-40b4-893a-924bb048a7be', filename: file.name, byte_count: file.size,
  created_at: '2026-12-17T00:00:00Z', total: 1, status: 'preview', processed: 0, rejected: 0,
  attempt: 0, error: null, checkpoint: 0, columns: ['id', 'note'], preview: [['001', 'a,b']],
  fingerprint: 'test',
}
const completed = { ...draft, status: 'completed', processed: 1, checkpoint: 1, attempt: 1 }

function transport() {
  const fetch = vi.fn<typeof window.fetch>()
  vi.stubGlobal('fetch', fetch)
  return fetch
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  location.hash = ''
})

test('rejects empty or non-CSV selections before connecting', () => {
  const fetch = transport()
  render(<NewImport />)
  const drop = screen.getByText('Drop a CSV file here')
  fireEvent.drop(drop, { dataTransfer: { files: [new File(['x'], 'image.png')] } })
  expect(screen.getByRole('alert').textContent).toContain('one CSV')
  fireEvent.drop(drop, { dataTransfer: { files: [new File([], 'empty.csv')] } })
  expect(screen.getByRole('alert').textContent).toContain('non-empty')
  expect(fetch).not.toHaveBeenCalled()
})

test('file retry retains the submission key and sends the original file', async () => {
  location.hash = '/new'
  const fetch = transport().mockRejectedValueOnce(new Error('offline'))
    .mockResolvedValueOnce(Response.json(draft, { status: 201 }))
  render(<NewImport />)
  fireEvent.change(screen.getByLabelText('CSV file'), { target: { files: [file] } })
  fireEvent.click(screen.getByText('Upload & preview'))
  expect((await screen.findByRole('alert')).textContent).toContain('Connection lost')
  fireEvent.click(screen.getByText('Upload & preview'))
  await waitFor(() => expect(location.hash).toBe('#/imports/' + draft.id))
  expect(fetch.mock.calls[0]?.[1]?.body).toBe(file)
  expect(fetch.mock.calls[0]?.[1]?.headers).toEqual(fetch.mock.calls[1]?.[1]?.headers)
  expect(fetch.mock.calls[0]?.[1]?.headers).toHaveProperty('Idempotency-Key')
})

test('preview requires confirmation, then displays real outcomes and download', async () => {
  const fetch = transport().mockResolvedValueOnce(Response.json(draft))
    .mockResolvedValueOnce(Response.json({ ...draft, status: 'queued' }, { status: 202 }))
    .mockResolvedValueOnce(Response.json(completed))
    .mockResolvedValueOnce(Response.json({
      items: [{ ordinal: 1, fields: draft.preview[0], outcome: 'processed', empty_cells: 0 }], total: 1,
    }))
  render(<ImportView id={draft.id} />)
  expect(await screen.findByText('001')).toBeTruthy()
  expect(fetch).toHaveBeenCalledTimes(1)
  fireEvent.click(screen.getByText('Start processing'))
  expect(await screen.findByText('Download CSV')).toBeTruthy()
  expect(await screen.findByText('Empty fields')).toBeTruthy()
  expect(screen.getByText(/Data quality has not been validated/)).toBeTruthy()
  expect(fetch.mock.calls[1]?.[0]).toBe('/api/v1/imports/' + draft.id + '/start')
})

test.each(['interrupted', 'failed'])('never offers incomplete %s output', async status => {
  transport().mockResolvedValueOnce(Response.json({ ...draft, status, error: status === 'failed' ? 'Invalid source' : null }))
  render(<ImportView id={draft.id} />)
  expect(await screen.findByText(status)).toBeTruthy()
  expect(screen.queryByText('Download CSV')).toBeNull()
})

test('history errors do not look like an empty workspace', async () => {
  transport().mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockResolvedValueOnce(Response.json({ items: [completed], total: 1 }))
  render(<History revision={0} />)
  fireEvent.click(await screen.findByText('Try again'))
  expect(await screen.findByText('demo.csv')).toBeTruthy()
})
