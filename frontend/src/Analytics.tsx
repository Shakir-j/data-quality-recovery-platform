import { useState } from 'react'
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
  if (!total) return null
  return <section className="card overview" aria-label="Workspace quality">
    <div>
      <h2>Record outcomes</h2>
      <p className="scope">{pages(total)} records · {population.length} reconciled {population.length === 1 ? 'import' : 'imports'} · latest revisions</p>
      <Distribution counts={counts} />
      <div className="legend">{['Accepted','Duplicates','Conflicts','Invalid'].map((s,i) =>
        <span key={s}>{s} <strong>{pages(counts[i]!)}</strong></span>)}</div>
    </div>
    <div className="activity">
      <p><strong>{runs.length ? pages(sum(r => r.flagged ?? 0)) : '—'}</strong> advisory flags</p>
      <span>{runs.length} of {population.length} imports scored · primary method</span>
      <a href="#/recovery" className="text-link">{recovering.length} interrupted, retried or failed →</a>
    </div>
  </section>
}

type Evidence = {
  ordinal: number; score: number; field: string; value: string; group: string | null
  lower: number; upper: number; deviation: number
}
type Method = { threshold: number; flagged: number; examples: Evidence[]; bands: number[]; scored: number }
type Report = { features: string[]; excluded: string[]; context: string | null; method: string
  accepted: number; methods: Record<string, Method>; reason?: string }
type AnalysisState = { status: string; attempt?: number; generation: number; report?: Report }
const ongoing = (r: AnalysisState) => ['queued','running','retry'].includes(r.status)
const labels: Record<string,string> = { context: 'Contextual IQR', iqr: 'Global IQR', forest: 'Isolation Forest' }
const number = (x: number) => Number(x.toPrecision(4)).toString()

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
          <div><div style={{width: (100*n/item.scored)+'%'}} /></div><strong>{pages(n)}</strong>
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
      {choice !== 'iqr' && report.context && ' · Reference groups by '+report.context}</p>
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
            <p>{forest ? 'Supporting comparison' : 'Statistical evidence'} · {e.field} is {e.value}.
              {' '}Reference limits {number(e.lower)} to {number(e.upper)}
              {e.group ? ' for '+report.context+' = '+e.group : ' across the import'}.
              {' '}Distance beyond the middle half · {number(e.deviation)} IQR.</p>
            <p>Check units and source values. Consider legitimate peaks and unusual combinations before investigating further.</p>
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
