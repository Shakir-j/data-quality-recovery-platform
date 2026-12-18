import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { App } from '../src/App'

const workspace = {
  id: '8fc795c8-6b8b-47a4-b934-724f087ff45b',
  created_at: '2026-12-16T00:00:00Z',
  expires_at: '2026-12-17T00:00:00Z',
}
const ready = () => Response.json({ status: 'ready' })
function transport() {
  const fetch = vi.fn<typeof window.fetch>()
  vi.stubGlobal('fetch', (path: string, init: RequestInit) => path.includes('/imports?')
    ? Promise.resolve(Response.json({ items: [], total: 0 })) : fetch(path, init))
  return fetch
}
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('initializes through the proxy and verifies the new browser cookie before showing history', async () => {
  const fetch = transport()
    .mockResolvedValueOnce(ready())
    .mockResolvedValueOnce(Response.json(workspace, { status: 201 }))
    .mockResolvedValueOnce(Response.json(workspace))
    .mockResolvedValueOnce(ready())
    .mockResolvedValueOnce(Response.json(workspace))
  render(<App />)
  expect(screen.getByText('Checking connection')).toBeTruthy()
  expect(screen.queryByText('No imports yet')).toBeNull()
  expect(await screen.findByText('No imports yet')).toBeTruthy()
  expect(screen.getByTitle(workspace.id)).toBeTruthy()
  expect(fetch).toHaveBeenNthCalledWith(2, '/api/v1/session', expect.objectContaining({
    method: 'POST', credentials: 'same-origin', headers: { 'X-DQP-Request': '1' },
  }))
  fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
  await screen.findByText('Connected')
  expect(fetch.mock.calls.map(([url, init]) => [url, init?.method])).toEqual([
    ['/api/v1/health/ready', 'GET'], ['/api/v1/session', 'POST'], ['/api/v1/session', 'GET'],
    ['/api/v1/health/ready', 'GET'], ['/api/v1/session', 'GET'],
  ])
})

test.each([
  [502, /API is unreachable/],
  [503, /storage is unavailable/],
] as const)('readiness failure %i blocks initialization until retry', async (status, message) => {
  const fetch = transport().mockResolvedValueOnce(new Response(null, { status }))
    .mockResolvedValueOnce(ready()).mockResolvedValueOnce(Response.json(workspace))
  render(<App />)
  expect((await screen.findByRole('alert')).textContent).toMatch(message)
  expect(fetch).toHaveBeenCalledTimes(1)
  fireEvent.click(screen.getByText('Try again'))
  expect(await screen.findByText('Connected')).toBeTruthy()
})

test('refresh of an expired session hides its details and requires explicit restart', async () => {
  const fetch = transport().mockResolvedValueOnce(ready()).mockResolvedValueOnce(Response.json(workspace))
    .mockResolvedValueOnce(ready()).mockResolvedValueOnce(new Response(null, { status: 401 }))
  render(<App />)
  fireEvent.click(await screen.findByText('Refresh'))
  expect(await screen.findByText('Start new session')).toBeTruthy()
  expect(screen.queryByTitle(workspace.id)).toBeNull()
  expect(fetch).toHaveBeenCalledTimes(4)
})

test('a rejected cookie cannot produce a connected dashboard', async () => {
  transport().mockResolvedValueOnce(ready()).mockResolvedValueOnce(Response.json(workspace, { status: 201 }))
    .mockResolvedValueOnce(new Response(null, { status: 401 }))
  render(<App />)
  expect(await screen.findByText(/Allow cookies/)).toBeTruthy()
  expect(screen.queryByTitle(workspace.id)).toBeNull()
})

test('ending a session requires confirmation and removes the workspace', async () => {
  const fetch = transport().mockResolvedValueOnce(ready()).mockResolvedValueOnce(Response.json(workspace))
    .mockResolvedValueOnce(new Response(null, { status: 204 }))
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: 'End session' }))
  fireEvent.click(screen.getByText('Cancel'))
  expect(fetch).toHaveBeenCalledTimes(2)
  fireEvent.click(screen.getByRole('button', { name: 'End session' }))
  const confirm = screen.getByRole('dialog').querySelector('.danger')
  if (!confirm) throw new Error('Missing confirmation')
  fireEvent.click(confirm)
  await waitFor(() => expect(screen.getByText('Start new session')).toBeTruthy())
  expect(fetch).toHaveBeenLastCalledWith('/api/v1/session?workspace_id=' + workspace.id, expect.objectContaining({ method: 'DELETE' }))
  expect(screen.queryByTitle(workspace.id)).toBeNull()
})

test('refresh stops when another tab has switched workspaces', async () => {
  transport().mockResolvedValueOnce(ready()).mockResolvedValueOnce(Response.json(workspace))
    .mockResolvedValueOnce(ready()).mockResolvedValueOnce(Response.json({ ...workspace, id: 'other' }))
  render(<App />)
  fireEvent.click(await screen.findByText('Refresh'))
  expect(await screen.findByRole('button', { name: 'Reload' })).toBeTruthy()
  expect(screen.queryByTitle(workspace.id)).toBeNull()
  expect(screen.queryByTitle('other')).toBeNull()
})
