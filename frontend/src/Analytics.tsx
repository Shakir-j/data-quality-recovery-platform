import { useState } from 'react'
import { Icon } from './Icon'
import { Feedback, Pager, pages, useData } from './controls'
import { problemText, request, type ImportItem, type ResultRow } from './api'

export function Distribution({ counts }: { counts: number[] }) {
  return <div className="distribution" aria-hidden="true">
    {counts.map((n,i) => <span key={i} style={{flex: n}} />)}
  </div>
}

export function Overview({ items }: { items: ImportItem[] }) {
  const population = items.filter(r => r.status === 'completed' && r.processor === 'reconciliation-v1')
  const runs = population.filter(r => r.analysis_status === 'completed' && !r.insufficient)
  const recovering = items.filter(r => r.attempt > 1 || ['interrupted','failed'].includes(r.status))
  const sum = (read: (r: ImportItem) => number) => population.reduce((s,r) => s+read(r),0)
  const total = sum(r => r.total)
  const dup = sum(r => r.duplicates ?? 0), conflict = sum(r => r.conflicts ?? 0)
  const invalid = sum(r => r.rejected)
  const counts = [total-dup-conflict-invalid,dup,conflict,invalid]
  if (!items.length) return null
  const rate = (count: number) => total ? pages(Math.round(10000 * count / total) / 100) + '%' : '—'
  const issues = invalid+conflict+dup
  const findings = sum(r => r.finding_count ?? 0)
  const changes = sum(r => (r.revision ?? 1)-1)
  const metrics = [
    ['Total imports', pages(items.length), population.length + ' reconciled', 'file'],
    ['Records processed', pages(total), 'Latest completed revisions', 'database'],
    ['Accepted', pages(counts[0]!), total ? rate(counts[0]!) + ' acceptance rate' : 'Awaiting results', 'check'],
    ['Validation pass rate', rate(total - invalid), pages(total - invalid) + ' passed validation', 'shield'],
  ] as const
  return <section className="card overview" aria-label="Workspace quality">
    <dl className="headline-metrics">{metrics.map(([label,value,note,icon]) =>
      <div key={label}><dt><Icon name={icon} size={17}/>{label}</dt>
        <dd>{value}</dd><dd>{note}</dd></div>)}</dl>
    <div className="balance">
      <h2>Record outcomes</h2>
      {total ? <>
        <div className="outcome-chart">
          <div className="outcome-ring" aria-hidden="true">
            <svg viewBox="0 0 100 100">{counts.map((n,i) => n > 0 && <circle key={i} cx="50" cy="50" r="43"
              pathLength="100" strokeDasharray={n*100/total+' 100'}
              strokeDashoffset={-100*counts.slice(0,i).reduce((a,b)=>a+b,0)/total} />)}</svg>
            <span>{rate(counts[0]!)}<small>accepted</small></span>
          </div>
          <div className="outcome-legend">{['Accepted','Duplicates','Conflicts','Invalid'].map((s,i) =>
            <div key={s}><span>{s}</span><b>{pages(counts[i]!)}{!i && ' rows'}</b><span>{rate(counts[i]!)}</span></div>)}</div>
        </div>
        <p className="scope">Duplicates and conflicts passed validation. Only unique, valid records are accepted.</p>
      </> : <p className="scope">Complete a reconciliation import to see quality metrics.</p>}
    </div>
    <div className="activity">
      <h2>Review activity</h2>
      <a className="priority" href={issues ? '#/recovery' : '#/results'}>
        <span><strong>{pages(issues)}</strong> outside acceptance</span><Icon name="right" size={17}/></a>
      <div className="review-totals">{population.every(r=>r.finding_count != null) && <span>{pages(findings)} findings</span>}
        <span>{changes} corrections or reversals</span></div>
      <p><strong>{runs.length ? pages(runs.reduce((n,r) => n+(r.flagged ?? 0),0)) : '—'}</strong> advisory flags</p>
      <span>{runs.length} of {population.length} {population.length === 1 ? 'import' : 'imports'} scored · primary method</span>
      {recovering.length ? <a href="#/recovery" className="text-link">{recovering.length} interrupted, retried or failed →</a>
        : <span>No interruptions, retries or failures</span>}
    </div>
  </section>
}

type Evidence = {
  ordinal: number; score: number; field: string; value: string; group: string | null
  lower: number; upper: number; deviation: number; reference_n?: number
}
type Method = { threshold: number; flagged: number; examples: Evidence[]; bands: number[]; scored: number }
type Report = { features: string[]; excluded: string[]; context: string | null; method: string
  accepted: number; methods: Record<string, Method>; reason?: string }
type AnalysisState = { status: string; attempt?: number; generation: number; report?: Report }
const ongoing = (r: AnalysisState) => ['queued','running','retry'].includes(r.status)
const labels: Record<string,string> = { context: 'Contextual IQR', iqr: 'Global IQR', forest: 'Isolation Forest' }
const number = (x: number) => Number(x.toPrecision(4)).toString()
const limit = (x: number) => Number(number(x)) === x ? String(x) : '≈ '+number(x)

function Explanation({ e, context, forest }: { e: Evidence; context: string | null; forest: boolean }) {
  const group = e.group != null ? 'with '+context+' = '+e.group : 'across this import'
  const direction = Number(e.value) > e.upper ? 'above' : Number(e.value) < e.lower ? 'below' : 'within'
  return <div className="explanation">
    <h4>{forest ? 'Unusual combination of values' : e.field + ' is unusually ' + (direction === 'above' ? 'high' : 'low')}</h4>
    <p>{forest && 'Supporting comparison only. '}<strong>{e.field} · {e.value}</strong> is {direction} the statistical
      range for accepted records {group}.</p>
    {e.reference_n !== undefined && <p>Reference range based on {pages(e.reference_n)} observed values
      {' '}of {e.field}, including this record. A flag alone does not indicate a validation failure.</p>}
    <dl className="limits">
      <div><dt>Lower limit</dt><dd>{limit(e.lower)}</dd></div>
      <div><dt>Upper limit</dt><dd>{limit(e.upper)}</dd></div>
      <div><dt>Beyond middle 50%</dt><dd>{number(e.deviation)} IQR</dd></div>
    </dl>
    {(limit(e.lower) !== String(e.lower) || limit(e.upper) !== String(e.upper)) &&
      <details><summary>Unrounded statistical limits</summary><p>{e.lower} to {e.upper}</p></details>}
    <p>These limits describe variation. {e.lower < 0 && 'A negative limit can occur even for a quantity that cannot be negative. '}
      Your validation rules still determine which values are allowed.</p>
    <p><strong>Check next</strong> · Compare {e.field} with the source, units and decimal placement.
      {forest ? ' Check how the measures fit together. The comparison cannot explain individual tree decisions.'
        : ' Check for a legitimate peak or a different group before treating it as an error.'}</p>
  </div>
}

function Source({ url, names }: {url: string; names: string[]}) {
  const { feedback, data } = useData<ResultRow>(url)
  return feedback || <div className="raw-fields">{data?.fields.map((f,i) =>
    <div key={i}><strong>{names[i]}</strong><code>{JSON.stringify(f)}</code></div>)}</div>
}

function Investigation({ report, base, revision, names }: {
  report: Report; base: string; revision: number; names: string[]
}) {
  const [choice, setChoice] = useState(report.method)
  const [offset, setOffset] = useState(0)
  const [selected, setSelected] = useState<number>()
  const item = report.methods[choice]!
  const forest = choice === 'forest'
  const cutoff = item.threshold
  return <>
    <div className="method-select">
      <label>Detection method
        <select value={choice} onChange={e => { setChoice(e.target.value); setOffset(0); setSelected(undefined) }}>
          {Object.keys(report.methods).map(m => <option value={m} key={m}>
            {labels[m]}{m === report.method ? ' · primary' : ''}</option>)}
        </select>
      </label>
      <p><strong>{pages(item.flagged)}</strong> flagged / {pages(item.scored)} scored</p>
    </div>
    <div className="evidence">
      <div>
        <h3>Score distribution</h3>
        {item.bands.map((n,i) => <div key={i} className="band">
          <span>{['≤ '+number(cutoff*.5),'> '+number(cutoff*.5)+' to '+number(cutoff*.8),
            '> '+number(cutoff*.8)+' to '+cutoff,'> '+cutoff+' · flag'][i]}</span>
          <div aria-hidden="true"><div style={{width: (100*n/item.scored)+'%'}} /></div>
          <strong>{pages(n)}</strong><small>{pages(Math.round(10000*n/item.scored)/100)}%</small>
        </div>)}
      </div>
      <div>
        <h3>How to read this</h3>
        <p>{forest ? 'Shorter paths through random trees give higher scores. The comparison range is statistical context only and does not explain the model’s decision.'
          : 'The score measures the largest distance beyond the middle 50% in interquartile ranges (IQR).'}
          {' '}Above {cutoff} triggers review. Higher means more unusual. Scores are not probabilities.</p>
      </div>
    </div>
    <p className="scope">Measures · {report.features.join(', ')} · {report.accepted} accepted
      {choice !== 'iqr' && report.context && ' · Reference groups by '+report.context}
      {forest && ' · The forest uses measures only. Groups inform the supporting range.'}</p>
    <details className="reference"><summary>Reference and exclusions</summary>
      <p>Exploratory fit on this revision. Groups with fewer than 20 observed values or zero spread use the global range.
        Missing cells skip statistical checks. The forest uses medians and needs two measures.
        Records with no observations are unscored.</p>
      <p>Excluded · {report.excluded.join(', ') || 'None'}. Verify that the suggested measures are meaningful before acting.</p>
    </details>
    {item.flagged === 0 ? <p className="notice">No scores exceeded this threshold.</p> :
      <div className="alerts">
        <h3>Review queue · highest scores first{item.flagged > 50 && ' · top 50 shown'}</h3>
        {item.examples.slice(offset,offset+5).map(e => <details key={choice+'-'+e.ordinal}
          open={selected === e.ordinal} className="alert-row">
          <summary onClick={event => {event.preventDefault(); setSelected(selected === e.ordinal ? undefined : e.ordinal)}}>
            <strong>Record #{e.ordinal}</strong><span>{e.field} · {e.value}</span>
            <b>Score {number(e.score)}</b></summary>
          {selected === e.ordinal && <div>
            <Explanation e={e} context={report.context} forest={forest} />
            <Source url={base+'/results/'+e.ordinal+'?revision='+revision} names={names} />
          </div>}
        </details>)}
        <Pager total={item.examples.length} offset={offset} change={setOffset} limit={5}/>
      </div>}
  </>
}

export function Analytics({ base, revision, names, accepted }: {
  base: string; revision: number; names: string[]; accepted: number
}) {
  const path = base+'/analysis?revision='+revision
  const { data, feedback, retry } = useData<AnalysisState>(path,0,ongoing)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  async function start(generation: number) {
    setBusy(true)
    setError('')
    try {
      await request(path + (generation ? '&retry_generation='+generation : ''),'POST')
      retry()
    } catch (e) { setError(problemText(e)) }
    finally { setBusy(false) }
  }
  return <section className="card analytics" id="analysis" aria-labelledby="analysis-title" tabIndex={-1}>
    <div className="row-title"><h2 id="analysis-title">Anomaly analysis</h2><span className="advisory">Advisory</span></div>
    <p className="scope">Revision {revision} · Only accepted records are compared. Flags never change validation or exports.</p>
    {error && <Feedback message={error} />}
    {feedback || (data && <>
      {data.status === 'available' && (accepted < 40 ?
        <p className="notice">Analysis needs 40 accepted records. This revision has {accepted}.</p> :
        <div className="analysis-start"><p>Explore unusual values and combinations using statistical ranges and Isolation Forest where eligible.</p>
          <button className="button primary" disabled={busy} onClick={() => start(0)}>Run analysis</button></div>)}
      {ongoing(data) && <p className="notice" role="status">Analysis {data.status} · Attempt {data.attempt || 1} of 3.
        You can leave this page while the worker runs.</p>}
      {data.status === 'failed' && <p className="notice" role="alert">Analysis failed. Your validated results are available.
        {data.generation < 3 && <button className="text-link" disabled={busy} onClick={() => start(data.generation)}>Retry analysis</button>}</p>}
      {data.status === 'cancelled' && <p className="notice">A correction cancelled this run. Reload to see the current revision.</p>}
      {data.report && (data.report.reason ? <p className="notice">{data.report.reason}</p> :
        <Investigation report={data.report} base={base} revision={revision} names={names} />)}
    </>)}
  </section>
}
