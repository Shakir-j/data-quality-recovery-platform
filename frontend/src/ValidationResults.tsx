import { useState } from 'react'
import { problemText, request, type ImportDetail, type Page, type ResultRow } from './api'
import { Feedback, Pager, pages, useData } from './controls'
import { Icon } from './Icon'

type Rule = { columns: number[]; code: string; message: string }
type Summary = {
  valid: number; invalid: number; total: number; pass_percent: number; finding_count: number
  counts: Record<string, number>; rules: Record<string, Rule>
  missing: number[]; invalid_by_column: number[]
}
type Inspection = ResultRow & { issues: Record<string, Rule> }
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

function Inspect({ path, n, names }: { path: string; n: number; names: string[] }) {
  const { data, feedback } = useData<Inspection>(path + '/results/' + n)
  if (!data || feedback) return feedback
  return <section className="record-detail" aria-label={'Record ' + n}>
    <h3>Record {n} · {data.outcome}</h3>
    {Object.entries(data.issues).map(([k, rule]) =>
      <Finding key={k} rule={rule} names={names} fields={data.fields} />)}
    <h4>Original fields</h4>
    <div className="raw-fields">
      {Array.from({length: Math.max(names.length, data.fields.length)}, (_, j) =>
        <div key={j}><strong>{names[j] ?? 'Extra field ' + (j + 1)}</strong>
          <code>{data.fields[j] === undefined ? 'Absent' : JSON.stringify(data.fields[j])}</code></div>)}
    </div>
  </section>
}

function Records({ path, names }: { path: string; names: string[] }) {
  const [offset, setOffset] = useState(0)
  const [filter, setFilter] = useState('')
  const [selected, setSelected] = useState<number>()
  const { data, feedback } = useData<Page<ResultRow>>(path + '/results?limit=20&offset=' + offset +
    (filter ? '&outcome=' + filter : ''))
  function move(n: number) { setSelected(undefined); setOffset(n) }
  return <section className="card validation-list">
    <div className="card-heading"><h2>Records</h2>
      <select aria-label="Filter records" value={filter} onChange={e => { setFilter(e.target.value); move(0) }}>
        <option value="">All records</option><option value="valid">Valid only</option>
        <option value="invalid">Invalid only</option></select></div>
    {feedback || (data && (!data.total ? <p className="notice">No records match this filter.</p> : <>
      {selected !== undefined && <Inspect n={selected} names={names} path={path} />}
      <div className="scroll" tabIndex={0} role="region" aria-label="Validated records">
        <table><thead><tr><th>Record</th><th>Outcome</th>
          {Array.from({length: Math.max(names.length, ...data.items.map(r => r.fields.length))}, (_, j) =>
            <th key={j}>{names[j] ?? 'Extra field ' + (j + 1)}</th>)}</tr></thead>
          <tbody>{data.items.map(row => <tr key={row.ordinal} className={row.outcome === 'invalid' ? 'ragged' : ''}>
            <th><button className="text-link" aria-expanded={selected === row.ordinal}
              onClick={e => {
                setSelected(selected === row.ordinal ? undefined : row.ordinal)
                e.currentTarget.closest('section')?.scrollIntoView?.({ block: 'start' })
              }}>{selected === row.ordinal ? 'Close' : 'Inspect'} #{row.ordinal}</button></th>
            <td>{row.outcome}</td>
            {Array.from({length: Math.max(names.length, row.fields.length)}, (_, i) =>
              <td key={i}>{row.fields[i] ?? <em>Absent</em>}</td>)}
          </tr>)}</tbody></table>
      </div>
      <Pager total={data.total} offset={offset} limit={20} change={move} />
    </>))}
  </section>
}

function Findings({ stats, names, path }: { stats: Summary; names: string[]; path: string }) {
  const [rule, setRule] = useState('')
  const [offset, setOffset] = useState(0)
  const { data, feedback } = useData<Page<Affected>>(path + '/findings?limit=5&offset=' + offset +
    (rule ? '&rule=' + encodeURIComponent(rule) : ''))
  return <section className="card validation-list">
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

function Downloads({ path, id }: { path: string; id: string }) {
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  async function download(kind: string) {
    setBusy(kind)
    setError('')
    try {
      const blob = await (await request(path + '/export?kind=' + kind)).blob()
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = kind + '-' + id + (kind === 'findings' ? '.json' : '.csv')
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(link.href), 30000)
    } catch (e) { setError(problemText(e)) }
    finally { setBusy('') }
  }
  return <>
    <div className="downloads">{Object.entries({valid: 'Valid CSV', invalid: 'Invalid CSV', findings: 'Findings JSON'})
      .map(([k, label]) => <button key={k} className="button" disabled={!!busy} onClick={() => download(k)}>
        <Icon name="download" size={16} />{busy === k ? 'Preparing…' : label}</button>)}</div>
    {error && <Feedback message={error} />}
    <p className="export-note">CSV protects formula prefixes. Invalid CSV can contain uneven rows.
      The JSON report includes original values for investigation.</p>
  </>
}

export function ValidationResults({ item }: { item: ImportDetail }) {
  const path = '/imports/' + item.id
  const { data, feedback } = useData<Summary>(path + '/summary')
  if (!data || feedback) return feedback
  return <>
    <section className="card profile">
      <h2>Validation summary</h2>
      <div className="metrics">{[
        ['Total records', pages(data.total)], ['Valid', pages(data.valid)], ['Invalid', pages(data.invalid)],
        ['Findings', pages(data.finding_count)], ['Pass rate', data.pass_percent + '%'],
      ].map(([label, value]) => <div key={label}><small>{label}</small><strong>{value}</strong></div>)}</div>
      <details><summary>Column profile and rule counts</summary>
        <p>Missing counts include optional fields. Each affected column counts a record once.
          Uneven rows count only at record level.</p>
        <div className="scroll"><table><thead><tr><th>Column</th><th>Missing</th><th>Invalid records</th></tr></thead>
          <tbody>{item.columns.map((name, i) => <tr key={i}><th>{name}</th>
            <td>{data.missing[i]}</td><td>{data.invalid_by_column[i]}</td></tr>)}</tbody></table></div>
        {Object.entries(data.rules).map(([k,r]) => <p key={k}>{title(r, item.columns)} · {data.counts[k]}</p>)}
      </details>
      <Downloads path={path} id={item.id} />
    </section>
    {data.invalid ? <Findings stats={data} names={item.columns} path={path} /> :
      <p className="notice">No findings. All records passed the confirmed rules.</p>}
    <Records path={path} names={item.columns} />
  </>
}
