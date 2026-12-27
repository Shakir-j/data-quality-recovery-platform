// A separate synthetic order book. Row 4 mirrors the city example in repair-orders.csv.
const orders = [
  ['A1', 'Chennai', 15], ['A2', 'New Delhi', 80], ['A1', 'Chennai', 15],
  ['A4', 'HYDERABAD', 15], ['A2', 'New Delhi', 120], ['A6', 'Bangalore', 60],
  ['A7', 'Chennai', -50], ['A8', 'Hyderabad', 72], ['A9', 'New Delhi', 240],
  ['A6', 'Bangalore', 60], ['A11', 'Chennai', 85], ['A12', 'Hyderabad', 35],
  ['A13', 'New Delhi', 52], ['A14', 'Bangalore', 148], ['A15', 'Chennai', 180],
  ['A16', 'Hyderabad', 72], ['A17', 'Chennai', 200], ['A18', 'New Delhi', 68],
  ['A19', 'Hyderabad', 72], ['A20', 'Chennai', 104], ['A9', 'New Delhi', 240],
  ['A22', 'Bangalore', 40], ['A23', 'Hyderabad', 160], ['A24', 'Chennai', 125]
]
const cities = ['Chennai', 'Hyderabad', 'New Delhi', 'Bangalore']
export const outcomes = ['Accepted', 'Duplicate', 'Conflict', 'Invalid']

export function snapshot(repaired) {
  const first = new Map()
  const counts = Object.fromEntries(outcomes.map(name => [name, 0]))
  const rows = orders.map(([id, original, amount], i) => {
    const number = i + 1
    const city = repaired && number === 4 ? 'Hyderabad' : original
    const ref = first.get(id)
    let status = 'Accepted'
    let reason = 'Valid fields and a new order ID.'
    if (!cities.includes(city) || amount <= 0) {
      status = 'Invalid'
      reason = amount <= 0 ? 'Amount must be positive. Check the source.' : 'City spelling must match the allowed list.'
    } else if (ref) {
      if (ref.city === city && ref.amount === amount) {
        status = 'Duplicate'
        reason = 'Same order ID, city and amount as #' + ref.number + '.'
      } else {
        status = 'Conflict'
        reason = 'Same ID as #' + ref.number + ', but the amount was ' + ref.amount.toFixed(2) + '.'
      }
    } else {
      first.set(id, { number, city, amount })
      if (city !== original) reason = 'City corrected from ' + original + '. ID remains unique.'
    }
    counts[status]++
    return { number, id, city, amount, status, reason }
  })
  return { rows, counts, passed: rows.length - counts.Invalid }
}

export function filterRows(rows, outcome, query) {
  const term = query.trim().toLowerCase()
  return rows.filter(r => (!outcome || r.status === outcome) &&
    [r.id, r.city, '#' + r.number].some(value => value.toLowerCase().includes(term)))
}

// Incoming monitor-*.csv deliveries only. Skip the incompatible schema in file 3.
export const deliveries = [
  { name: 'Baseline', file: '1-baseline', total: 100, accepted: 100, detail: 'East and West split evenly. The median amount is 105.' },
  { name: 'Healthy', file: '2-healthy', total: 102, accepted: 102, detail: 'Two more orders arrived. Both regions are represented equally and the median stays at 105.' },
  { name: 'Drop', file: '4-drop', total: 60, accepted: 36, detail: '12 missing regions and 12 duplicates. East disappears and the median amount rises from 105 to 804.5.' },
  { name: 'Recovery', file: '5-recovery', total: 100, accepted: 100, detail: 'Both regions return, with 50 orders each. The median falls back to 105 and every order passes.' }
]

// Original held-out injection experiment in docs/evaluation.md. Precision, recall, F1.
export const scores = {
  Orders: [[.8333, .2083, .3333], [.8261, .7917, .8085], [.5185, .5833, .5490]],
  Bikes: [[.1690, .2353, .1967], [.3182, .8235, .4590], [.3361, .4020, .3661]]
}
