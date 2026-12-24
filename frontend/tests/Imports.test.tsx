import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { History, ImportView, NewImport } from '../src/Imports'

const workspaceId = '8fc795c8-6b8b-47a4-b934-724f087ff45b'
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
  render(<NewImport workspaceId={workspaceId} />)
  const drop = screen.getByText('Drop a CSV file here')
  fireEvent.drop(drop, { dataTransfer: { files: [new File(['x'], 'image.png')] } })
  expect(screen.getByRole('alert').textContent).toContain('one CSV')
  fireEvent.drop(drop, { dataTransfer: { files: [new File([], 'empty.csv')] } })
  expect(screen.getByRole('alert').textContent).toContain('non-empty')
  expect(fetch).not.toHaveBeenCalled()
})

test.each([
  ['queued', 0, 'Waiting for the local worker'],
  ['interrupted', 1, 'retry automatically'],
  ['interrupted', 5, 'No retries remain'],
  ['running', 2, 'Recovery in progress'],
  ['failed', 5, 'Partial results cannot be downloaded'],
] as const)('explains %s attempt %i without downloads', async (status, attempt, text) => {
  transport().mockResolvedValue(Response.json({ ...draft, status, attempt, attempt_limit: 5,
    total: 1000, checkpoint: attempt ? 250 : 0 }))
  render(<ImportView id={draft.id} />)
  expect(await screen.findByText(new RegExp(text))).toBeTruthy()
  if (attempt) expect(screen.getByText(new RegExp('Attempt ' + attempt + ' of 5 · 250 records saved'))).toBeTruthy()
  expect(screen.queryByText('Download CSV')).toBeNull()
})

test('recovery history requests scoped records and identifies completed retries', async () => {
  const fetch = transport().mockResolvedValue(Response.json({items: [{...completed, attempt: 2}], total: 1}))
  render(<History revision={0} workspaceId={workspaceId} recovery />)
  expect(await screen.findByText('Recovered')).toBeTruthy()
  expect(fetch.mock.calls[0]?.[0]).toContain('workspace_id=' + workspaceId + '&recovery_only=true')
})

test('file retry retains the submission key and sends the original file', async () => {
  location.hash = '/new'
  const fetch = transport().mockRejectedValueOnce(new Error('offline'))
    .mockResolvedValueOnce(Response.json(draft, { status: 201 }))
  render(<NewImport workspaceId={workspaceId} />)
  fireEvent.change(screen.getByLabelText('CSV file'), { target: { files: [file] } })
  fireEvent.click(screen.getByText('Upload & preview'))
  expect((await screen.findByRole('alert')).textContent).toContain('Connection lost')
  fireEvent.click(screen.getByText('Upload & preview'))
  await waitFor(() => expect(location.hash).toBe('#/imports/' + draft.id))
  expect(fetch.mock.calls[0]?.[0]).toContain('workspace_id=' + workspaceId)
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
  render(<History revision={0} workspaceId={workspaceId} />)
  fireEvent.click(await screen.findByText('Try again'))
  expect(await screen.findByText('demo.csv')).toBeTruthy()
})

test('history uses the same unambiguous local date format as workspace details', async () => {
  transport().mockResolvedValueOnce(Response.json({ items: [completed], total: 1 }))
  render(<History revision={0} workspaceId={workspaceId} />)
  const link = await screen.findByRole('link', { name: new RegExp(completed.filename) })
  expect(link.getAttribute('href')).toBe('#/imports/'+completed.id)
  const time = link.querySelector('time')
  expect(time?.dateTime).toBe(completed.created_at)
  expect(time?.textContent).toMatch(/\d+ Dec 2026.*\d+:\d+/)
})

test('a stale tab cannot list a replacement workspace under the previous identity', async () => {
  const fetch = transport().mockResolvedValueOnce(new Response(null, { status: 412 }))
  render(<History revision={0} workspaceId={workspaceId} />)
  expect((await screen.findByRole('alert')).textContent).toContain('Workspace changed')
  expect(fetch.mock.calls[0]?.[0]).toContain('workspace_id=' + workspaceId)
})

test('upload capacity errors preserve the selection and show retry advice', async () => {
  transport().mockResolvedValueOnce(Response.json({
    error: { code: 'UPLOAD_BUSY', message: 'Uploads are busy. Retry with the same file.' },
  }, { status: 503 }))
  render(<NewImport workspaceId={workspaceId} />)
  fireEvent.change(screen.getByLabelText('CSV file'), { target: { files: [file] } })
  fireEvent.click(screen.getByText('Upload & preview'))
  expect((await screen.findByRole('alert')).textContent).toContain('Retry with the same file')
  expect(screen.getByText('demo.csv')).toBeTruthy()
})

test('JSON paste submits the original text and keeps the same key on retry', async () => {
  const fetch = transport().mockRejectedValue(new Error('offline'))
  render(<NewImport workspaceId={workspaceId} />)
  fireEvent.click(screen.getByText('JSON'))
  const raw = '{"id":"001","amount":12345678901234567890.1000}'
  fireEvent.change(screen.getByLabelText('Or paste JSON'), {target:{value:raw}})
  for (let i=0; i<2; i++) {
    fireEvent.click(screen.getByText('Upload & preview'))
    await screen.findByRole('alert')
  }
  const [url, init] = fetch.mock.calls[0]!
  const retry = fetch.mock.calls[1]![1]
  expect(String(url)).toContain('/imports/json?filename=records.json')
  expect(new Headers(init?.headers).get('Content-Type')).toBe('application/json')
  expect(await (init?.body as File).text()).toBe(raw)
  expect(new Headers(init?.headers).get('Idempotency-Key')).toEqual(new Headers(retry?.headers).get('Idempotency-Key'))
})
