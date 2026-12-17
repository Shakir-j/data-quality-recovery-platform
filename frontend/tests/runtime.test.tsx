import { render } from '@testing-library/react'
import { Bar, BarChart } from 'recharts'
import { expect, test } from 'vitest'

test('Recharts renders an SVG data mark in the React test environment', () => {
  const view = render(
    <BarChart width={320} height={160} data={[{ count: 3 }]}>
      <Bar dataKey="count" isAnimationActive={false} />
    </BarChart>,
  )
  try {
    expect(view.container.querySelector('svg .recharts-bar-rectangle path')).not.toBeNull()
  } finally {
    view.unmount()
  }
})
