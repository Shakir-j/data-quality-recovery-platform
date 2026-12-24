import { useState } from 'react'
import { problemText, request } from './api'
import { Feedback, useCatalog, useData } from './controls'

type Group = { id: string; name: string; count: number }
type Counts = { total: number; accepted: number; invalid: number; duplicates: number; conflicts: number; missing: number; cells: number }
type Entry = { id: string; filename: string; created_at: string; total: number; revision: number; status: string
  analysis?: string; flagged?: number | null; source?: Counts; current?: Counts; contract?: string }
export type Finding = { field: string; previous: string; current: string; severity: string; explanation: string; action: string; source: string }
type Value = number | null
type Profile = { rows: number; missing: number; distinct: number | string; incompatible: number; median: Value; iqr: Value }
type Report = { prior?: string; note: string; findings: Finding[]
  changes: { name: string; previous: Value; current: Value; delta: Value; relative: Value }[]
  fields: { name: string; previous: Profile; current: Profile }[] }

const number = (x: Value) => x === null ? '—' : x.toLocaleString('en-US', { maximumFractionDigits: 2 })
const rate = (x: number, n: number) => n ? number(100*x/n) + '%' : '—'
const when = (row: Entry) => new Date(row.created_at).toLocaleString()
const title = (row: Entry) => row.filename + ' · ' + when(row)

function exportBaseline(name: string, row: Entry) {
  if (!row.source || !row.contract) return
  // Keep this allowlist independent of future history or profiling fields.
  const {total, accepted, invalid, duplicates, conflicts, missing, cells} = row.source
  download('source-baseline.json', {format:'source-v1', name, contract:row.contract, created_at:row.created_at,
    source:{total, accepted, invalid, duplicates, conflicts, missing, cells}})
}

export function download(name: string, data: object) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([JSON.stringify(data)], { type: 'application/json' }))
  link.download = name
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

export function DatasetPicker({value, busy, change}: {value: string; busy: boolean; change: (id: string) => void}) {
  const {data, feedback} = useData<Group[]>(useCatalog('/datasets'))
  if (!data || feedback) return feedback
  return <div className="monitor tools">
    <label>Dataset<select value={value} disabled={busy} onChange={e => change(e.target.value)}>
      <option value="">Independent import</option>
      {value && !data.some(g => g.id === value) && <option value={value}>Unavailable dataset</option>}
      {data.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}
    </select></label>
    <a className="text-link" href="#/datasets">Manage datasets</a>
  </div>
}

export function Datasets() {
  const path = useCatalog('/datasets')
  const {data, feedback} = useData<Group[]>(path)
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function create() {
    setBusy(true)
    setError('')
    try {
      const group = await (await request(path, 'POST', undefined, {name: name.trim()})).json()
      if (location.hash === '#/datasets') location.hash = '/datasets/' + group.id
    } catch (e) { setError(problemText(e)) } finally { setBusy(false) }
  }
  return <div className="monitor">
    <div className="heading"><div><h1>Datasets</h1>
      <p>Track recurring deliveries together. Each file keeps its own records and validation history.</p></div></div>
    <section className="card">
      <form className="tools" onSubmit={e => { e.preventDefault(); void create() }}>
        <label>Dataset name<input value={name} maxLength={80} placeholder="Daily customer orders"
          onChange={e => setName(e.target.value)} /></label>
        <button className="button primary" disabled={busy || !name.trim() || !data}>
          {busy ? 'Creating…' : data?.some(g => g.name === name.trim()) ? 'Open dataset' : 'Create dataset'}</button>
      </form>
      {error && <Feedback message={error} />}
      <p className="support">Temporary workspace · Export a source baseline before expiry to compare future deliveries.</p>
      {feedback}
      {data && !data.length && <p className="notice">Create your first dataset, then add a CSV or JSON import.</p>}
      {data?.map(g => <a key={g.id} className="dataset-row" href={'#/datasets/'+g.id}>
        <strong>{g.name}</strong><span>{g.count} {g.count === 1 ? 'import' : 'imports'} →</span></a>)}
    </section>
  </div>
}

export function Findings({items}: {items: Finding[]}) {
  if (!items.length) return <p className="support">No differences flagged by the available checks.</p>
  const groups = new Map<string,Finding[]>()
  for (const f of items) {
    const kind = f.source === 'Declared' || f.source === 'Header' ? 'Schema changes'
      : /Median shift|Category mix/.test(f.explanation) ? 'Distribution shifts'
      : /percentage points| up .* points/.test(f.explanation) ? 'Quality deterioration'
      : 'Investigate source'
    const label = kind+' · '+f.severity
    groups.set(label,[...(groups.get(label) ?? []), f])
  }
  return <div className="signals">{Array.from(groups, ([label,rows]) =>
    <details key={label} open={rows.length <= 2 || rows[0]!.severity === 'critical'}>
      <summary>{label} ({rows.length}) · {Array.from(new Set(rows.map(f=>f.field))).slice(0,3).join(', ')}
        {new Set(rows.map(f=>f.field)).size>3 && ' …'}</summary>
      {rows.map((f,i)=><div key={i} className="signal">
        <strong>{f.field} · {f.explanation}</strong><span>{f.previous} → {f.current}</span><p>{f.action}</p>
      </div>)}
    </details>)}</div>
}

function ReportView({report}: {report: Report}) {
  const acceptance = report.changes.find(c=>c.name==='Accepted %')?.delta
  const incompatible = report.note.includes('Different contracts')
  return <>
    {incompatible ? <p className="notice"><strong>Schema comparison only.</strong> The validation or identity rules differ.
      Choose a matching baseline to compare rates and distributions.</p> : <p className="support">{report.note}</p>}
    {acceptance != null && acceptance !== 0 && <p className={'movement '+(acceptance>0?'better':'worse')}>
      {acceptance>0 ? 'Acceptance recovery' : 'Acceptance deterioration'} · {acceptance>0?'+':''}{number(acceptance)} percentage points
      <small>Observed R1 change. Distribution shifts are advisory.</small></p>}
    {!!report.prior && <Findings items={report.findings} />}
    {!!report.changes.length && <>
      <div className="scroll" tabIndex={0} role="region" aria-label="Source metric changes">
        <table><thead><tr><th>Source R1</th><th>Baseline</th><th>Selected</th><th>Change</th><th>Relative %</th></tr></thead>
          <tbody>{report.changes.map(c => <tr key={c.name}><th>{c.name}</th>
            <td>{number(c.previous)}</td><td>{number(c.current)}</td>
            <td>{number(c.delta)}{c.name !== 'Records' && c.delta !== null ? ' pp' : ''}</td><td>{number(c.relative)}</td></tr>)}</tbody>
        </table>
      </div>
      <p className="support">pp = percentage points. A dash means unavailable, including relative change from zero. Warnings are investigation prompts, never validation errors.</p>
    </>}
    {!!report.fields.length && <details><summary>Field profiles · baseline → selected</summary>
      <p className="support">Completeness uses rows with the expected width. Distinct and numeric summaries use non-missing, parseable values.
        A count of 512+ means more than 512 distinct values. The exact count is unavailable. IQR is the middle 50% spread.</p>
      <Profiles fields={report.fields}/>
      <div className="scroll" tabIndex={0} role="region" aria-label="Field comparisons">
        <table><thead><tr><th>Field</th><th>Complete</th><th>Distinct</th><th>Type errors</th><th>Median</th><th>IQR</th></tr></thead>
          <tbody>{report.fields.map(({name, previous:a, current:b}) => <tr key={name}><th>{name}</th>
            <td>{rate(a.rows-a.missing,a.rows)} → {rate(b.rows-b.missing,b.rows)}</td>
            <td>{a.distinct} → {b.distinct}</td><td>{a.incompatible} → {b.incompatible}</td>
            <td>{number(a.median)} → {number(b.median)}</td><td>{number(a.iqr)} → {number(b.iqr)}</td></tr>)}</tbody></table>
      </div>
    </details>}
  </>
}

function Profiles({fields}: {fields:Report['fields']}) {
  const [index, choose] = useState(0)
  const field = fields[index] ?? fields[0]!
  const pair = [field.previous,field.current]
  return <div className="profiles">
    <label>Compare field<select value={index} onChange={e=>choose(Number(e.target.value))}>
      {fields.map((f,i)=><option key={f.name} value={i}>{f.name}</option>)}</select></label>
    {pair.map((p,i)=><div key={i}><strong>{i?'Selected':'Baseline'}</strong>
      <p>Complete · {rate(p.rows-p.missing,p.rows)}</p>
      {!!p.rows && <meter min={0} max={p.rows} value={p.rows-p.missing} aria-label={'Completeness '+(i?'selected':'baseline')}/>}
      {p.iqr !== null && <><p>Median {number(p.median)} · IQR {number(p.iqr)}</p>
        <meter aria-label={'Interquartile range '+(i?'selected':'baseline')} min={0} max={Math.max(...pair.map(q=>q.iqr??0))||1} value={p.iqr}/></>}
    </div>)}
  </div>
}

function Compare({path, old, current, index}: {path: string; old: Entry[]; current: Entry; index: number}) {
  const [prior, setPrior] = useState(old.findLast(r => r.contract === current.contract)?.id ?? '')
  const [external, setExternal] = useState<Report>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const url = path+'/compare/'+current.id
  async function read(file: File) {
    setExternal(undefined)
    setError('')
    if (file.size > 131072) return setError('Choose a source JSON file under 128 KiB.')
    setBusy(true)
    try {
      setExternal(await (await request(url,'POST',{file, key: crypto.randomUUID()})).json())
    } catch (e) { setError(problemText(e)) } finally { setBusy(false) }
  }
  return <>
    <div className="tools">
      <label>Earlier baseline · source R1<select disabled={busy} value={prior}
        onChange={e => { setPrior(e.target.value); setError(''); setExternal(undefined) }}>
        {!old.some(r => r.contract === current.contract) && <option disabled value="">No earlier match</option>}
        {old.map((r,i) => <option key={r.id} value={r.id}>#{i+1} {title(r)}{r.contract !== current.contract ? ' · schema only' : ''}</option>)}
        <option value="file">Load exported baseline…</option>
      </select></label>
    </div>
    <p className="support">Comparing with #{index+1} {title(current)} · R1. The most recent earlier match is selected by default.</p>
    {old.map((r,i) => r.id === prior && <p key={r.id} className="support">Baseline · #{i+1} {title(r)} · R1</p>)}
    {prior === 'file' ? <>
      <p className="notice">Only load trusted JSON for this same dataset name and rule set. Aggregate counts are compared in memory.</p>
      <label className="tools">Source baseline<input type="file" accept=".json" disabled={busy}
        onChange={e => { const file = e.target.files?.[0]; if (file) void read(file); e.target.value = '' }} /></label>
      {busy && <p role="status">Checking baseline…</p>}
      {error && <Feedback message={error} />}
      {external && <><p>Baseline · {external.prior}</p><ReportView report={external} /></>}
    </> : prior ? <LocalReport key={prior} path={url+'?baseline='+prior} /> :
      <p className="notice">Add another delivery with matching rules, select an earlier schema or load an exported baseline.</p>}
  </>
}

function LocalReport({path}: {path: string}) {
  const {data, feedback} = useData<Report>(path)
  return feedback ?? (data && <ReportView report={data} />)
}

const metrics = ['Records', 'Acceptance %', 'Missing %', 'Duplicates %', 'Conflicts %', 'Validation pass %']
function value(m: Counts, index: number) {
  if (!index) return m.total
  if (index === 5) return 100*(m.total-m.invalid)/m.total
  if (index === 2) return m.cells ? 100*m.missing/m.cells : null
  return 100*(index === 1 ? m.accepted : index === 3 ? m.duplicates : m.conflicts)/m.total
}

function Trends({rows, selected}: {rows: Entry[]; selected: Entry}) {
  const [metric, setMetric] = useState(1)
  const same = rows.filter(r => r.source && r.contract === selected.contract)
  const max = metric ? 100 : Math.max(...same.map(r => r.total))
  return <>
    <div className="tools"><label>Source trend<select value={metric} onChange={e => setMetric(Number(e.target.value))}>
      {metrics.map((m,i) => <option key={m} value={i}>{m}</option>)}</select></label>
      <span>Matching contracts through this delivery · R1</span></div>
    {rows.length !== same.length && <p className="scope">{rows.length-same.length} gap{rows.length-same.length === 1 ? '' : 's'} · unfinished imports or different rules.
      Each position is one import in upload order.</p>}
    {same.length < 2 ? <p className="support">Two comparable deliveries are needed for a trend.</p> :
      <TrendChart key={metric+selected.id} rows={rows} selected={selected} metric={metric} max={max}/>}

  </>
}

function TrendChart({rows,selected,metric,max}: {rows:Entry[]; selected:Entry;metric:number;max:number}) {
  const [focus,setFocus] = useState(rows.length-1)
  const points = rows.map((r,i)=>{
    const n = r.source && r.contract===selected.contract ? value(r.source,metric) : null
    return {x:40+520*i/(rows.length-1),y:130-110*(n??0)/max,n,
      label:n===null?'Gap':number(n)+(metric?'%':'')}
  })
  return <div className="timeline-chart">
    <div className="chart-readout" aria-live="polite">{rows[focus]?.filename} · {metrics[metric]} · <b>{points[focus]?.label}</b></div>
    <div className="scroll" role="region" aria-label="Trend by upload order" tabIndex={0}>
      <svg viewBox="0 0 600 164" role="img" aria-label={metrics[metric]+' by import order. Exact values follow.'}>
        {[20,75,130].map(y=><path key={y} d={'M40 '+y+' H560'} stroke="#dce4eb" />)}
        {points.map(({x,y,n,label},i)=>{
          const prior=points[i-1]
          return <g key={rows[i]!.id} onMouseEnter={()=>setFocus(i)} onClick={()=>setFocus(i)}>
            {prior && prior.n!==null && n!==null && <line x1={prior.x} y1={prior.y} x2={x} y2={y} stroke="var(--teal)" strokeWidth={2}/>}
            {n===null ? <text x={x} y={80}>×</text> : <circle cx={x} cy={y} r={i===focus?6:4} fill="var(--teal)" stroke="white"/>}
            {points.length<=9 && <text x={x} y={y-9}>{label}</text>}
            <text x={x} y={151}>{i+1}</text>
            <rect x={x-12} width={24} height={154} fill="transparent"><title>{rows[i]!.filename+' · '+label}</title></rect>
          </g>
        })}
      </svg>
    </div>
    <div className="trend-list">{points.map((p,i)=><button key={i} aria-pressed={i===focus} title={rows[i]!.filename}
      onFocus={()=>setFocus(i)} onClick={()=>setFocus(i)}>{i+1} · {p.label}</button>)}</div>
  </div>
}

function HistoryTable({items}: {items: Entry[]}) {
  return <div className="scroll" tabIndex={0} role="region" aria-label="Dataset history">
    <table><thead><tr><th>Delivery</th><th>Revision</th><th>Rows</th><th>Accepted</th><th>Invalid</th>
      <th>Duplicates</th><th>Conflicts</th><th>Pass</th><th>Acceptance</th><th>Missing</th><th>Analysis</th></tr></thead>
      <tbody>{items.flatMap(r => (r.revision > 1 ? [1, r.revision] : [1]).map(rev => {
        const m = rev === 1 ? r.source : r.current
        return <tr key={r.id+rev}><td><a href={'#/imports/'+r.id} className="text-link">{r.filename}</a><small>{when(r)}</small></td>
          <td>{rev === 1 ? 'Source' : 'Current'} R{rev}</td><td>{r.total}</td>
          {m ? <><td>{m.accepted}</td><td>{m.invalid}</td><td>{m.duplicates}</td><td>{m.conflicts}</td>
            <td>{rate(m.total-m.invalid,m.total)}</td><td>{rate(m.accepted,m.total)}</td><td>{rate(m.missing,m.cells)}</td>
            <td>{rev !== r.revision ? '—' : r.flagged != null ? r.flagged+' flagged / '+m.accepted : r.analysis ?? 'Not run'}</td></>
            : <td colSpan={8}>{r.status}</td>}</tr>
      }))}</tbody>
    </table>
  </div>
}

export function Timeline({id}: {id: string}) {
  const path = '/datasets/'+id
  const {data, feedback, retry} = useData<{name: string; items: Entry[]}>(path)
  const [choice, setChoice] = useState('')
  if (!data || feedback) return feedback
  const rows = data.items.filter(r => r.source)
  const row = rows.find(r => r.id === choice) ?? rows.at(-1)
  const index = row ? rows.indexOf(row) : -1
  return <div className="monitor">
    <a className="text-link" href="#/datasets">← All datasets</a>
    <div className="heading"><div><h1>{data.name}</h1><p>{data.items.length} imports · {rows.length} completed · Temporary workspace</p></div>
      <div className="actions"><button className="button" onClick={retry}>Refresh</button>
        <a className="button primary" href={'#/new/'+id}>Add import</a></div></div>
    {row ? <section className="card">
      <h2>Incoming quality</h2>
      <div className="tools"><label>Completed delivery<select value={row.id} onChange={e => setChoice(e.target.value)}>
        {rows.map((r,i) => <option key={r.id} value={r.id}>#{i+1} {title(r)}</option>)}</select></label>
        <button className="button" onClick={() => exportBaseline(data.name, row)}>Export baseline</button></div>
      <p className="support">Baseline files include the dataset name, timestamp, rule digest and source counts. Keep them private.</p>
      <Trends rows={data.items.slice(0,data.items.indexOf(row)+1)} selected={row} />
      <h2 className="divider">What changed?</h2>
      <Compare key={row.id} path={path} old={rows.slice(0,index)} current={row} index={index} />
    </section> : <p className="card">Complete an import to establish a source baseline. Add the next file to compare deliveries.</p>}
    {!!data.items.length && <section className="card"><h2>Import history</h2>
      <p className="support">Open a filename for current results. Pass includes duplicates and conflicts. Acceptance excludes them. Missing counts empty or marked cells in correctly sized rows. Trends use original values only.</p>
      <HistoryTable items={data.items} /></section>}
  </div>
}
