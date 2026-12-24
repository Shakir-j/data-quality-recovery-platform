import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { Repairs } from '../src/Repairs'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

test('a full repair page groups 200 candidates without extra requests', async () => {
  const items = Array.from({ length: 200 }, (_, index) => ({
    ordinal: index + 1, original: 'east', value: 'East', column: 0, field: 'region', method: 'category',
    rule: 'c0.ALLOWED', issue: 'Unknown region', risk: 'Deterministic', evidence: 'Allowed label',
    remaining: [], token: String(index),
  }))
  const fetch = vi.fn().mockResolvedValue(Response.json({ total: 201, items, limit: 200 }))
  vi.stubGlobal('fetch', fetch)
  const { container } = render(<Repairs base="/imports/full" revision={1} unresolved={201} names={['region']} refresh={vi.fn()} />)
  const start = performance.now()
  fireEvent.click(screen.getByText('Review repair suggestions'))
  const button = await screen.findByText('Select group (200)')
  const count = container.querySelectorAll('*').length
  const split = performance.now()
  fireEvent.click(button)
  expect(screen.getByText('Preview selected (200)')).toBeTruthy()
  expect(count).toBeLessThan(200)
  expect(container.querySelectorAll('*').length).toBeLessThan(200)
  expect(fetch).toHaveBeenCalledTimes(1)
  console.info('Repair DOM before/after, load/select ms', count, container.querySelectorAll('*').length,
    Math.round(split-start), Math.round(performance.now()-split))
})
