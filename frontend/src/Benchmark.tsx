import { useState } from 'react'
import evidence from './benchmark.json'
import { pages } from './controls'
import './benchmark.css'

const datasets = { beans: 'Dry Bean', energy: 'Appliances Energy', parcels: 'Synthetic parcels' }
const methods = { iqr: 'Global IQR', context: 'Contextual IQR', forest: 'Isolation Forest', residual: 'Context-adjusted forest' }
type Dataset = keyof typeof datasets
const percent = (value: number | null) => value === null ? '—' : (100*value).toFixed(1)+'%'

type Series = { name: string; value: number; detail: string }

function Ranks({ rows, max }: {rows: Series[]; max: number}) {
  return <div className="ranking">
    {rows.map(row => <div key={row.name}><span>{row.name}</span>
      <div aria-hidden="true"><i style={{ width: (100*row.value/max)+'%' }} /></div><strong>{row.detail}</strong></div>)}
  </div>
}

function RepairEvidence() {
  const [metric,select] = useState<'coverage'|'precision'|'correct'|'incorrect'|'abstain'>('coverage')
  const { trees, conditional } = evidence.missing.test.methods
  const rules = evidence.rules.test.total
  return <>
    <h3>Recovering a missing variety</h3>
    <p>One label hidden on each of {pages(trees.n)} held-out UCI Dry Bean records. Deterministic rules proposed
      {' '}{evidence.missing.test.deterministic_calls} replacements without an equality reference.</p>
    <label className="measure">Repair measure<select value={metric} onChange={e=>select(e.target.value as typeof metric)}>
      <option value="coverage">Coverage</option><option value="precision">Precision</option>
      <option value="correct">Correct offers</option><option value="incorrect">Incorrect offers</option>
      <option value="abstain">Abstentions</option></select></label>
    <Ranks rows={[conditional,trees].map((r,i)=>({name:i?'Extra Trees':'Size and shape bins',value:r[metric],
      detail:metric==='precision'||metric==='coverage' ? percent(r[metric]) : pages(r[metric])}))}
      max={metric==='precision'||metric==='coverage'?1:trees.n} />
    <p>Full scale · {metric==='precision'?'100% of offers':metric==='coverage'?'100% of hidden labels':pages(trees.n)+' hidden labels'}</p>
    <div className="scroll" role="region" aria-label="Missing variety comparison" tabIndex={0}>
      <table><thead><tr><th>Method</th><th>Correct / offered</th><th>Precision</th><th>Coverage</th><th>Incorrect</th><th>Abstained</th></tr></thead>
        <tbody>{([['Size and shape bins', conditional], ['Extra Trees', trees]] as const).map(([label, row]) =>
          <tr key={label}><th scope="row">{label}</th><td>{pages(row.correct)} / {pages(row.calls)}</td>
            <td>{percent(row.precision)}</td><td>{percent(row.coverage)}</td><td>{pages(row.incorrect)}</td><td>{pages(row.abstain)}</td></tr>)}</tbody>
      </table>
    </div>
    <p>The bins skipped entire varieties. Extra Trees covered more cases across all seven varieties,
      with {trees.incorrect} wrong suggestions. ML is limited to the verified Dry Bean demo with its local public archive.
      Check each suggestion before approving.</p>
    <details><summary>How did rules handle mixed errors?</summary>
      <p>Separate exercise on the same records. Rules detected {pages(rules.detected_cells)} of {pages(rules.bad_cells)} damaged cells.
        The first suggestion restored {pages(rules.correct_cells)} cells in {pages(rules.proposed)} attempts and fully repaired
        {' '}{pages(rules.restored_rows)} of {pages(rules.dirty_rows)} damaged rows. Some rows had two errors.</p>
    </details>
  </>
}

function AlertEvidence() {
  const [dataset, setDataset] = useState<Dataset>('beans')
  const [metric,select] = useState<'hits_at_k'|'f1'|'untouched_alerts'>('hits_at_k')
  const results = evidence.anomaly.test.domains[dataset]
  const { n, injections, k } = results.context
  return <>
    <div className="method-select"><h3>Reviewing unusual records</h3>
      <label>Benchmark dataset
        <select value={dataset} onChange={e => setDataset(e.target.value as Dataset)}>
          {Object.entries(datasets).map(([key,label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </label>
    </div>
    <p aria-live="polite">{pages(injections)} controlled changes among {pages(n)} records.
      Compare discoveries in the top {k} scores at the same review budget.</p>
    <label className="measure">Alert measure<select value={metric} onChange={e=>select(e.target.value as typeof metric)}>
      <option value="hits_at_k">Discoveries in top {k}</option><option value="f1">F1 score</option>
      <option value="untouched_alerts">Untouched alerts</option></select></label>
    <Ranks rows={(Object.keys(methods) as (keyof typeof methods)[]).map(key=>({
      name:methods[key], value:results[key][metric], detail:metric==='f1'? results[key].f1.toFixed(3)
        : pages(results[key][metric])+' / '+pages(metric==='hits_at_k'? k:n)
    }))} max={metric==='f1'?1:metric==='hits_at_k'?k:n} />
    <div className="scroll" role="region" aria-label="Anomaly method comparison" tabIndex={0}>
      <table><thead><tr><th>Method</th><th>Found in top {k}</th><th>F1</th><th>Alerts on untouched copy</th></tr></thead>
        <tbody>{(Object.keys(methods) as (keyof typeof methods)[]).map(key => {
          const row = results[key]
          return <tr key={key}><th scope="row">{methods[key]}</th>
            <td>{row.hits_at_k} / {k}</td><td>{row.f1.toFixed(3)}</td><td>{pages(row.untouched_alerts)} / {pages(n)}</td></tr>
        })}</tbody>
      </table>
    </div>
    <p>{dataset === 'parcels' ? 'Untouched parcels are known clean in this simulation.' :
      'Untouched UCI observations have no verified error labels. Their alerts measure review volume.'}
      {' '}F1 balances precision and recall at validation-selected thresholds.
      The adjusted forest remains experimental. Live analysis fits the accepted revision with its own fixed thresholds.</p>
  </>
}

export function Benchmark({expanded=false}: {expanded?:boolean}) {
  return <details className="benchmark card" open={expanded}>
    <summary>Benchmark evidence <span>Offline evaluation</span></summary>
    <p>Controlled errors on public and synthetic data. These results do not measure your uploads. Live statistical alerts are advisory.</p>
    <RepairEvidence />
    <AlertEvidence />
  </details>
}
