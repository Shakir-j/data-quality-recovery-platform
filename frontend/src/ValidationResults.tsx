import { useState } from 'react'
import { problemText, request, type ImportDetail, type Page, type ResultRow } from './api'
import { Feedback, Pager, pages, useData } from './controls'
import { Correction, CorrectionHistory } from './Corrections'
import { Repairs } from './Repairs'
import { Icon } from './Icon'
import { Analytics, Distribution } from './Analytics'

type Route = (suffix: string) => string
type Rule = { columns: number[]; code: string; message: string }
type Summary = {
  accepted?: number; duplicate?: number; conflict?: number
  invalid_percent?: number; accepted_percent?: number; duplicate_percent?: number; conflict_percent?: number
  valid: number; invalid: number; total: number; pass_percent: number; finding_count: number
  counts: Record<string, number>; rules: Record<string, Rule>
  missing: number[]; invalid_by_column: number[]
}
type Inspection = ResultRow & {
  editable?: boolean; uploaded?: string[]; uploaded_types?: string[]; revision?: number
  original?: string[]; reason?: string; differences?: number[]
  issues: Record<string, Rule> }
type Affected = { ordinal: number; fields: string[]; issues: string[] }

function title(rule: Rule, names: string[]) {
  return (rule.columns.map(i => names[i]).join(', ') || 'Record') + ' · ' + rule.code
}

function Finding({ rule, names, fields }: { rule: Rule; names: string[]; fields: string[] }) {
  return <div className="finding"><strong>{title(rule, names)}</strong>
    <p>{rule.message}</p>
    <code>{rule.columns.length ? rule.columns.map(i => names[i] + ' = ' + JSON.stringify(fields[i])).join(' · ')
      : 'Observed ' + fields.length + ' fields'}</code>
  </div>
}

function Inspect({ path, n, names, navigate, edit, refresh }: { edit: string; refresh: () => void; navigate: (n: number) => void; path: Route; n: number; names: string[] }) {
  const { data, feedback } = useData<Inspection>(path('/results/' + n))
  if (!data || feedback) return feedback
  return <section className="record-detail" aria-label={'Record ' + n}>
    <h3>Record {n} · {data.outcome}</h3>
    {Object.entries(data.issues).map(([k, rule]) =>
      <Finding key={k} rule={rule} names={names} fields={data.fields} />)}
    {data.original && data.related_ordinal && <>
      <p className="match-reason">{data.outcome === 'duplicate'
        ? 'All values match after applying the confirmed types and rules.'
        : 'The business key matches, but the highlighted values differ.'} <code>{data.reason}</code></p>
      <button type="button" className="text-link" onClick={() => navigate(data.related_ordinal!)}>
        Open accepted record #{data.related_ordinal}</button>
      <div className="scroll" tabIndex={0} role="region" aria-label="Record comparison">
      <table className="comparison-table"><thead><tr><th>Column</th><th>Accepted #{data.related_ordinal}</th>
        <th>Current #{n}</th></tr></thead><tbody>{names.map((name, i) =>
        <tr key={i} className={data.differences?.includes(i) ? 'differs' : undefined}>
          <th>{name}{data.differences?.includes(i) && <small>Different</small>}</th>
          <td>{JSON.stringify(data.original![i])}</td><td>{JSON.stringify(data.fields[i])}</td>
        </tr>)}</tbody></table></div>
    </>}
    {!data.original && <><h4>{data.uploaded ? 'Current fields' : 'Original fields'}</h4>
    <div className="raw-fields">
      {Array.from({length: Math.max(names.length, data.fields.length)}, (_, j) =>
        <div key={j}><strong>{names[j] ?? 'Extra field ' + (j + 1)}</strong>
          <code>{data.fields[j] === undefined ? 'Absent' : JSON.stringify(data.fields[j])}</code></div>)}
    </div></>}
    {data.value_types && <p className="support">JSON fields · {data.value_types.map((t,i) =>
      names[i] + ' (' + (t === 'string' && data.fields[i] === '' ? 'empty string' : t) + ')').join(' · ')}</p>}
    {data.uploaded && <details className="correction"><summary>Uploaded values</summary>
      {names.map((name, i) => <p key={i}>{name} <code>{JSON.stringify(data.uploaded![i])}</code>
        {data.uploaded_types && ' · ' + data.uploaded_types[i]}</p>)}</details>}
    {data.editable && data.revision && data.revision < 101 && <Correction path={edit} fields={data.fields} names={names}
      ordinal={n} revision={data.revision} refresh={refresh} />}
    {data.editable === false && <p className="support">{data.outcome === 'invalid'
      ? 'Uneven fields cannot be mapped safely. Repair the source and reimport.'
      : 'Accepted records and exact duplicates are read-only.'}</p>}
  </section>
}

function Records({ path, names, reconciled, edit, refresh }: {
  reconciled: boolean; path: Route; names: string[]; edit: string; refresh: () => void
}) {
  const [offset, setOffset] = useState(0)
  const [filter, setFilter] = useState('')
  const [selected, setSelected] = useState<number>()
  const [origin,setOrigin] = useState<{n:number; filter:string; offset:number}>()
  const { data, feedback } = useData<Page<ResultRow>>(path('/results?limit=20&offset=' + offset +
    (filter ? '&outcome=' + filter : '')))
  function move(n: number) { setSelected(undefined); setOrigin(undefined); setOffset(n) }
  return <section className="card validation-list" id="records" tabIndex={-1}>
    <div className="card-heading"><h2>Records</h2>
      <select aria-label="Filter records" value={filter} onChange={e => { setFilter(e.target.value); move(0) }}>
        <option value="">All records</option>
        {reconciled ? <><option value="accepted">Accepted only</option>
          <option value="duplicate">Duplicates only</option><option value="conflict">Conflicts only</option></>
          : <option value="valid">Valid only</option>}
        <option value="invalid">Invalid only</option></select></div>
    {feedback || (data && (!data.total ? <p className="notice">No records match this filter.</p> : <>
      {origin && <button className="text-link return-record" onClick={() => {
        setFilter(origin.filter); setOffset(origin.offset); setSelected(origin.n); setOrigin(undefined)
      }}>← Return to record #{origin.n}</button>}
      {selected !== undefined && <Inspect key={selected} edit={edit} refresh={refresh} n={selected} names={names} path={path}
        navigate={n => { setOrigin({n:selected,filter,offset}); setFilter(''); setOffset(Math.floor((n - 1) / 20) * 20); setSelected(n) }} />}
      <div className="scroll" tabIndex={0} role="region" aria-label="Validated records">
        <table><thead><tr><th>Record</th><th>Outcome</th>
          {Array.from({length: Math.max(names.length, ...data.items.map(r => r.fields.length))}, (_, j) =>
            <th key={j}>{names[j] ?? 'Extra field ' + (j + 1)}</th>)}</tr></thead>
          <tbody>{data.items.map(row => <tr key={row.ordinal} className={row.outcome === 'invalid' ? 'ragged' : ''}>
            <th><button className="text-link" aria-expanded={selected === row.ordinal}
              onClick={e => {
                setOrigin(undefined); setSelected(selected === row.ordinal ? undefined : row.ordinal)
                e.currentTarget.closest('section')?.scrollIntoView?.({ block: 'start' })
              }}>{selected === row.ordinal ? 'Close' : 'Inspect'} #{row.ordinal}</button></th>
            <td>{row.outcome}{row.related_ordinal && ' → #' + row.related_ordinal}</td>
            {Array.from({length: Math.max(names.length, row.fields.length)}, (_, i) =>
              <td key={i}>{row.fields[i] ?? <em>Absent</em>}</td>)}
          </tr>)}</tbody></table>
      </div>
      <Pager total={data.total} offset={offset} limit={20} change={move} />
    </>))}
  </section>
}

function Findings({ stats, names, path }: { stats: Summary; names: string[]; path: Route }) {
  const [rule, setRule] = useState('')
  const [offset, setOffset] = useState(0)
  const { data, feedback } = useData<Page<Affected>>(path('/findings?limit=5&offset=' + offset +
    (rule ? '&rule=' + encodeURIComponent(rule) : '')))
  return <section className="card validation-list" id="findings" tabIndex={-1}>
    <div className="card-heading"><h2>Findings</h2>
      <select aria-label="Filter findings" value={rule} onChange={e => { setRule(e.target.value); setOffset(0) }}>
        <option value="">All rules</option>
        {Object.entries(stats.rules).map(([key, r]) => <option key={key} value={key}>
          {title(r, names)} ({stats.counts[key]})</option>)}</select></div>
    {feedback || (data && <>
      <p className="notice">{pages(data.total)} affected records · grouped by original record number</p>
      {data.items.map(r => <details key={r.ordinal} className="affected">
        <summary>Record {r.ordinal} · {r.issues.length} {r.issues.length === 1 ? 'finding' : 'findings'}</summary>
        {r.issues.map(k => <Finding key={k} names={names} rule={stats.rules[k]!} fields={r.fields} />)}
      </details>)}
      <Pager total={data.total} offset={offset} limit={5} change={setOffset} />
    </>)}
  </section>
}

function Downloads({ path, id, reconciled }: { reconciled: boolean; path: Route; id: string }) {
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  async function download(kind: string) {
    setBusy(kind)
    setError('')
    try {
      const blob = await (await request(path('/export?kind=' + kind))).blob()
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = kind + '-' + id + (kind === 'findings' || kind === 'reconciliation' ? '.json' : '.csv')
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(link.href), 30000)
    } catch (e) { setError(problemText(e)) }
    finally { setBusy('') }
  }
  return <>
    <div className="downloads" id="exports" tabIndex={-1}>{Object.entries(reconciled ? {
      accepted: 'Accepted CSV', duplicate: 'Duplicates CSV', conflict: 'Conflicts CSV',
      invalid: 'Invalid CSV', reconciliation: 'Reconciliation JSON', findings: 'Findings JSON',
    } : {valid: 'Valid CSV', invalid: 'Invalid CSV', findings: 'Findings JSON'})
      .map(([k, label]) => <button key={k} className="button" disabled={!!busy} onClick={() => download(k)}>
        <Icon name="download" size={16} />{busy === k ? 'Preparing…' : label}</button>)}</div>
    {error && <Feedback message={error} />}
    <p className="export-note">CSV protects formula prefixes. Invalid CSV can contain uneven rows.{' '}
      {reconciled ? 'Reconciliation JSON includes this revision’s rows and match references. Findings JSON covers invalid rows.'
        : 'The JSON report includes original values for investigation.'}</p>
  </>
}

export function ValidationResults({ item, refresh = () => window.location.reload() }: {
  item: ImportDetail; refresh?: () => void
}) {
  const base = '/imports/' + item.id
  const path = (suffix: string) => base + suffix +
    (item.revision ? (suffix.includes('?') ? '&' : '?') + 'revision=' + item.revision : '')
  const { data, feedback } = useData<Summary>(path('/summary'))
  if (!data || feedback) return feedback
  const reconciled = data.accepted !== undefined
  return <>
    <section className="card profile" id="quality" tabIndex={-1}>
      <h2>{reconciled ? 'Reconciliation summary' : 'Validation summary'}</h2>
      {reconciled && item.revision && <p role="status">Revision {item.revision} · {item.revision >= 101 ? 'Approval limit reached.' : 'Inspect an invalid or conflicting record to propose a correction.'}</p>}
      {reconciled && <div className="outcomes">{[
        ['Accepted', data.accepted, data.accepted_percent], ['Duplicates', data.duplicate, data.duplicate_percent],
        ['Conflicts', data.conflict, data.conflict_percent], ['Invalid', data.invalid, data.invalid_percent],
      ].map(([label, count, rate]) => <div key={label}><small>{label}</small>
        <strong>{pages(Number(count))}</strong> <span>{rate}%</span></div>)}</div>}
      {reconciled && <Distribution counts={[data.accepted!,data.duplicate!,data.conflict!,data.invalid]}/>}
      <div className="metrics">{[
        ['Total records', pages(data.total)], [reconciled ? 'Passed validation' : 'Valid', pages(data.valid)],
        ...(!reconciled ? [['Invalid', pages(data.invalid)]] : []),
        ['Findings', pages(data.finding_count)], ['Pass rate', data.pass_percent + '%'],
      ].map(([label, value]) => <div key={label}><small>{label}</small><strong>{value}</strong></div>)}</div>
      {reconciled && <p className="export-note">Duplicates and conflicts passed validation. Only accepted records
        enter the clean export. Percentages use all records.</p>}
      <details><summary>Column profile and rule counts</summary>
        <p>Missing counts include optional fields. Each affected column counts a record once.
          Uneven rows count only at record level.</p>
        <div className="scroll" tabIndex={0} role="region" aria-label="Column quality"><table><thead><tr><th>Column</th><th>Missing</th><th>Invalid records</th></tr></thead>
          <tbody>{item.columns.map((name, i) => <tr key={i}><th>{name}</th>
            <td>{data.missing[i]}</td><td>{data.invalid_by_column[i]} <meter aria-label={'Invalid '+name} min={0} max={data.total} value={data.invalid_by_column[i]} /></td></tr>)}</tbody></table></div>
        {Object.entries(data.rules).map(([k,r]) => <p key={k}>{title(r, item.columns)} · {data.counts[k]} <meter aria-label={title(r,item.columns)} min={0} max={data.finding_count || 1} value={data.counts[k]} /></p>)}
      </details>
      <Downloads reconciled={reconciled} path={path} id={item.id} />
    </section>
    {reconciled && item.revision && item.processor === 'reconciliation-v1' &&
      <>
        <Repairs base={base} revision={item.revision} names={item.columns} refresh={refresh}
          unresolved={data.invalid + (data.conflict ?? 0)} />
        <Analytics base={base} revision={item.revision} names={item.columns} accepted={data.accepted!} />
      </>}
    {item.revision && item.revision > 1 && <CorrectionHistory base={base} revision={item.revision}
      refresh={refresh} names={item.columns} path={path('/corrections')} />}
    {data.invalid ? <Findings stats={data} names={item.columns} path={path} /> :
      <p className="notice">No findings. All records passed the confirmed rules.</p>}
    <Records reconciled={reconciled} path={path} names={item.columns} edit={base + '/corrections'} refresh={refresh} />
  </>
}
