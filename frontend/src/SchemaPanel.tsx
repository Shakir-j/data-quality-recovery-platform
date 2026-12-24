import { useRef, useState } from 'react'
import { request, problemText } from './api'
import { Feedback, useData } from './controls'
import { RuleCheck, SaveRules } from './Templates'

const types = { string: 'String', integer: 'Integer', decimal: 'Decimal', boolean: 'Boolean',
  date: 'Date', datetime: 'Date and time' }
type Kind = keyof typeof types
const formats: Partial<Record<Kind, string[]>> = {
  string: ['', 'digits', 'alphanumeric'], boolean: ['true/false', 'yes/no', '1/0'],
  date: ['YYYY-MM-DD', 'DD/MM/YYYY', 'MM/DD/YYYY'],
  datetime: ['YYYY-MM-DDTHH:mm:ss', 'YYYY-MM-DD HH:mm:ss'],
}
const ops = { eq: 'Equals', ge: '≥', gt: '>', le: '≤', lt: '<', sum: 'Equals sum of' }
type Op = keyof typeof ops
type Comparison = { op: Op; columns: number[] }
type Column = {
  name: string; kind: Kind; format: string | null; required?: boolean; trim?: boolean
  markers?: string[]; allowed?: string[]; case_sensitive?: boolean
  min_length?: number | null; max_length?: number | null; precision?: number | null; scale?: number | null
  minimum?: string | null; maximum?: string | null; exclude_min?: boolean; exclude_max?: boolean
}
type Suggestion = Column & { reason: string; examples: string[] }
export type Config = { business_key?: number[]; columns: Column[]; comparisons: Comparison[] }
type Review = { dataset_id?: string; dataset_name?: string; compatible?: {label:string; digest:string}[]; reconciliation?: boolean; config_digest: string | null; config: Config | null; frozen: boolean
  sample_size: number; skipped: number; suggestions: Suggestion[] }

function numeric(kind: Kind) {
  return kind === 'integer' || kind === 'decimal'
}

function changeType(c: Column, kind: Kind) {
  const next: Column = { name: c.name, kind, trim: c.trim, required: c.required,
    markers: c.markers, format: formats[kind]?.[0] || null }
  const removed: string[] = []
  const notes: string[] = []
  for (const [key, exclusive] of [['minimum', 'exclude_min'], ['maximum', 'exclude_max']] as const) {
    const value = c[key]
    if (!value) continue
    const label = (c[exclusive] ? 'exclusive ' : '') + key + ' ' + value
    if (!numeric(c.kind) || !numeric(kind)) {
      removed.push(label)
      continue
    }
    // Work on digits directly. Number would round large exact boundaries.
    const bound = kind === 'integer' ? value.replace(/\.0+$/, '') : value
    if (!/^[+-]?[0-9]{1,38}$/.test(bound)) {
      notes.push('Removed ' + label + '. An Integer boundary must be a whole number of up to 38 digits.')
      continue
    }
    next[key] = bound
    next[exclusive] = c[exclusive]
    if (bound !== value) notes.push('Kept ' + label + ' as ' + bound + ' using integer notation.')
  }
  if (c.format) removed.push('format ' + c.format)
  if (c.precision != null) removed.push('precision ' + c.precision)
  if (c.scale != null) removed.push('scale ' + c.scale)
  if (c.min_length != null) removed.push('minimum length ' + c.min_length)
  if (c.max_length != null) removed.push('maximum length ' + c.max_length)
  if (c.allowed?.length) removed.push('allowed values and case matching')
  if (removed.length) notes.push('Removed ' + removed.join(', ') + '. These ' + types[c.kind] +
    ' settings do not apply to ' + types[kind] + '.')
  return { next, notes }
}

function comparisonText(rule: Comparison, columns: Column[]) {
  const [left, ...right] = rule.columns.map(i => columns[i]?.name ?? '…')
  return left + ' ' + (rule.op === 'sum' || rule.op === 'eq' ? '=' : ops[rule.op]) + ' ' + right.join(' + ')
}

function comparisonProblem(rule: Comparison, columns: Column[]) {
  if (rule.columns.includes(-1)) return 'Choose all comparison columns.'
  const kinds = rule.columns.map(i => columns[i]!.kind)
  if (kinds.every(numeric)) return ''
  if (rule.op === 'sum') return 'A sum requires numeric columns, including the total.'
  if (kinds[0] !== kinds[1]) return 'Use matching types or two numeric columns.'
  if (rule.op !== 'eq' && kinds[0] !== 'date' && kinds[0] !== 'datetime')
    return 'Ordering requires numbers or matching date or time types.'
  return ''
}

function integerProblem(c: Column) {
  if (c.kind !== 'integer') return ''
  if ([c.minimum, c.maximum].some(x => x && !/^[+-]?[0-9]{1,38}$/.test(x)))
    return c.name + ' needs whole-number bounds of up to 38 digits.'
  const cap = 10n ** 38n - 1n
  const first = c.minimum ? BigInt(c.minimum) + (c.exclude_min ? 1n : 0n) : -cap
  const last = c.maximum ? BigInt(c.maximum) - (c.exclude_max ? 1n : 0n) : cap
  return first > last ? c.name + ' has no integer within its bounds. Adjust the limits before saving.' : ''
}

function describe(c: Column, key = false) {
  return [key ? 'Required key' : c.required ? 'Required' : 'Optional', c.format, c.trim && 'Trim spaces',
    c.markers?.length && 'Missing ' + JSON.stringify(c.markers),
    c.minimum && 'Minimum ' + (c.exclude_min ? '> ' : '≥ ') + c.minimum,
    c.maximum && 'Maximum ' + (c.exclude_max ? '< ' : '≤ ') + c.maximum,
    c.precision != null && 'Precision ' + c.precision, c.scale != null && 'Scale ' + c.scale,
    c.min_length != null && 'Min length ' + c.min_length, c.max_length != null && 'Max length ' + c.max_length,
    c.allowed?.length && (c.case_sensitive === false ? 'Ignore case ' : 'Match case ') + JSON.stringify(c.allowed),
  ].filter(Boolean).join(' · ')
}

function Identity({ config, change }: { config: Config; change?: (key: number[]) => void }) {
  const key = config.business_key
  if (!key) return null
  return <section className="identity" aria-label="Record identity">
    <h3>Record identity</h3>
      {change && <p><strong>Required</strong> checks for a value. A <strong>business key</strong> identifies the same entity across rows.
        For orders, require the customer when needed and use the order ID alone to match.</p>}
    <p><strong>{key.length ? 'Business key · ' + key.map(i => config.columns[i]!.name).join(' + ')
      : 'Full record · exact duplicates only'}</strong></p>
    <p>Only records that pass validation can match. The first accepted record in this file is the reference.
      {key.length ? ' Every key field is mandatory. Different values under the same key create a conflict.'
        : ' Compare all typed values. Select one or more key columns to detect conflicts.'}</p>
    {change && <details><summary>Choose business key columns</summary>
      <div className="key-options">{config.columns.map((c, i) =>
        <label key={i} className="check"><input type="checkbox" aria-label={'Key ' + c.name}
          checked={key.includes(i)} onChange={e => change(e.target.checked
            ? [...key, i].sort((a,b) => a-b) : key.filter(k => k !== i))} />{c.name}</label>)}</div>
      {!!key.length && <button type="button" className="text-link" onClick={() => change([])}>Use full record</button>}
    </details>}
  </section>
}

export function Saved({ config }: { config: Config }) {
  return <>
    <Identity config={config} />
      <div className="scroll schema-review" tabIndex={0} role="region" aria-label="Saved rules"><table><thead><tr><th>Column</th><th>Selected type</th><th>Rules</th></tr></thead>
      <tbody>{config.columns.map((c,i) => <tr key={c.name}><th>{c.name}</th>
        <td>{types[c.kind]}</td><td>{describe(c, config.business_key?.includes(i))}</td></tr>)}</tbody></table></div>
    <div className="review-comparisons"><strong>Column comparisons · {config.comparisons.length}</strong>
      {config.comparisons.map((rule, i) => <p key={i}>{comparisonText(rule, config.columns)}</p>)}
    </div>
  </>
}

function FieldEditor({ c, hint, update, notice, isKey }: {
  c: Column; isKey?: boolean; hint: Suggestion; notice?: string; update: (next: Column, notes?: string[]) => void
}) {
  const patch = (values: Partial<Column>) => update({ ...c, ...values })
  const temporal = c.kind === 'date' || c.kind === 'datetime'
  const count = (key: 'min_length' | 'max_length' | 'scale' | 'precision', label: string) =>
    <label>{label}<input type="number" step={1} min={key === 'max_length' || key === 'precision' ? 1 : 0}
      max={c.kind === 'decimal' ? 38 : 4096} value={c[key] ?? ''}
      onChange={e => patch({ [key]: e.target.value === '' ? null : Number(e.target.value) })} /></label>
  const list = (key: 'markers' | 'allowed', title: string) =>
    <label>{title}<textarea rows={2} value={(c[key] ?? []).join('\n')}
      onChange={e => patch({ [key]: e.target.value ? e.target.value.split('\n') : [] })} /></label>
  const bound = (key: 'minimum' | 'maximum', exclusive: 'exclude_min' | 'exclude_max', title: string) =>
    <div><label>{title}<input type="text" value={c[key] ?? ''} maxLength={128}
      placeholder={temporal ? c.format! : 'No limit'} onChange={e =>
        patch({ [key]: e.target.value || null, [exclusive]: !!e.target.value && !!c[exclusive] })} /></label>
      <label className="check"><input type="checkbox" disabled={!c[key]} checked={!!c[exclusive]}
        onChange={e => patch({ [exclusive]: e.target.checked })} />Exclusive {key}</label></div>
  return <div className="field-editor">
    <div className="field-main">
      <div className="field-label"><strong>{c.name}</strong>
        <small>{hint.examples.map(v => JSON.stringify(v.length > 50 ? v.slice(0, 50) + '…' : v)).join(' · ') || 'No populated sample'}</small>
        <small>Suggested {types[hint.kind]}{hint.reason && ' · ' + hint.reason}</small>
      </div>
      <label>Selected type<select aria-label={'Type for ' + c.name} value={c.kind} onChange={e => {
        const kind = e.target.value as Kind
        const { next, notes } = changeType(c, kind)
        update(next, notes)
      }}>{Object.entries(types).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      <label className="check"><input aria-label={'Required ' + c.name} type="checkbox" checked={isKey || !!c.required} disabled={isKey}
        onChange={e => patch({ required: e.target.checked })} />Required</label>
      {formats[c.kind] && <label>Format<select aria-label={'Format for ' + c.name} value={c.format ?? ''}
        onChange={e => {
          const format = e.target.value || null
          if (temporal && (c.minimum || c.maximum)) {
            const bounds = [c.minimum && 'minimum ' + c.minimum, c.maximum && 'maximum ' + c.maximum]
            update({ ...c, format, minimum: null, maximum: null, exclude_min: false, exclude_max: false },
              ['Removed ' + bounds.filter(Boolean).join(' and ') + ' to avoid reading the old dates in a new format.'])
          } else patch({ format })
        }}>
        {formats[c.kind]!.map(f => <option key={f} value={f}>{f || 'Any text'}</option>)}</select></label>}
    </div>
    <p className="active-rules"><strong>Active rules</strong> {describe(c, isKey)}
      {isKey && (c.required ? ' · Required even if removed from the key.' : ' · Required automatically while part of the key.')}
    </p>
    {notice && <p role="status" className="rule-change">{notice}</p>}
    <details><summary>Rules for {c.name}</summary>
      <div className="settings">
        <label className="check"><input type="checkbox" checked={!!c.trim}
          onChange={e => patch({ trim: e.target.checked })} />Trim outer whitespace for checks</label>
        {list('markers', 'Missing markers · one per line, up to 8')}
        {c.kind === 'string' && <>
          {count('min_length', 'Minimum length')}{count('max_length', 'Maximum length')}
          {list('allowed', 'Allowed values · one per line, up to 32')}
          {!!c.allowed?.length && <label className="check"><input type="checkbox"
            checked={c.case_sensitive !== false} onChange={e => patch({ case_sensitive: e.target.checked })} />
            Match case for allowed values</label>}
        </>}
        {(temporal || c.kind === 'integer' || c.kind === 'decimal') && <>
          {bound('minimum', 'exclude_min', 'Minimum')}{bound('maximum', 'exclude_max', 'Maximum')}
        </>}
        {c.kind === 'decimal' && <>{count('precision', 'Precision · significant digits')}{count('scale', 'Scale · decimal places')}</>}
      </div>
      {c.kind === 'decimal' && <p>For 12.30, precision is 4 digits and scale is 2 decimal places. Both limits are maxima.</p>}
      {c.kind === 'datetime' && <p>Local wall time to the second. Timezone offsets are unsupported.</p>}
      <button type="button" className="text-link" onClick={() => update({name: c.name, kind: c.kind,
        format: formats[c.kind]?.[0] || null})}>Clear rules</button>
    </details>
  </div>
}

function Comparisons({ config, change }: { config: Config; change: (rules: Comparison[]) => void }) {
  const rules = config.comparisons
  return <div className="comparisons">
    <h3>Compare columns</h3>
    <p>Choose a target on the left and compare it with the other columns. Missing or invalid inputs skip that comparison.</p>
    {rules.map(({ op, columns }, i) => {
      const replace = (next: Comparison) => change(rules.map((r, k) => k === i ? next : r))
      const select = (j: number) => <label key={j}>{j ? 'Operand ' + j : 'Target'}
        <select required value={columns[j]} onChange={e => replace({ op,
          columns: columns.map((v, k) => j === k ? Number(e.target.value) : v) })}>
          <option value={-1} disabled>Choose column</option>
          {config.columns.map((c, k) => <option key={k} disabled={columns.includes(k) && columns[j] !== k}
            value={k}>{c.name}</option>)}
        </select></label>
      const rule = rules[i]!
      const issue = comparisonProblem(rule, config.columns)
      return <div className="rule-line" key={i}>
        {select(0)}
        <label>Comparison<select value={op} onChange={e => {
          const next = e.target.value as Op
          replace({op: next, columns: next === 'sum' ? [...columns, -1] : columns.slice(0, 2)})
        }}>{Object.entries(ops).map(([key, label]) => <option value={key} key={key}
          disabled={key === 'sum' && config.columns.length < 3}>{label}</option>)}</select></label>
        {columns.slice(1).map((_, k) => select(k + 1))}
        {op === 'sum' && columns.length < Math.min(9, config.columns.length) &&
          <button type="button" className="text-link" onClick={() => replace({op, columns: [...columns, -1]})}>Add operand</button>}
        {columns.length > 3 && <button type="button" className="text-link"
          onClick={() => replace({op, columns: columns.slice(0, -1)})}>Remove last operand</button>}
        <button type="button" className="text-link" onClick={() => change(rules.filter((_, j) => i !== j))}>Remove rule</button>
        <div className="rule-preview">
          {!columns.includes(-1) && <strong>{comparisonText(rule, config.columns)}</strong>}
          {issue && <p className="rule-change" role="alert">{issue} Edit or remove this comparison.</p>}
        </div>
      </div>
    })}
    <button className="button" type="button" disabled={rules.length >= 8}
      onClick={() => change([...rules, { op: 'eq', columns: [-1, -1] }])}>Add comparison</button>
  </div>
}

function Editor({ path, review, started }: { path: string; review: Review; started: () => void }) {
  const [config, setConfig] = useState<Config>(() => review.config ?? {
    business_key: review.reconciliation ? [] : undefined,
    columns: review.suggestions.map(({name, kind, format}) => ({name, kind, format})), comparisons: [],
  })
  const [origin, setOrigin] = useState<{label:string; config:Config}>({
    label:review.config ? 'Saved draft' : 'Inferred defaults', config,
  })
  const [ack, setAck] = useState(false)
  const [token, setToken] = useState(review.config_digest)
  const [editing, setEditing] = useState(!review.config)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [search, setSearch] = useState('')

  const compatible = review.compatible ?? []
  const mandatory = config.columns.filter((c,i)=>c.required || config.business_key?.includes(i)).length
  const constrained = config.columns.filter(c => c.allowed?.length || c.minimum != null || c.maximum != null ||
    c.min_length != null || c.max_length != null || c.precision != null || c.scale != null).length
  const permissive = !mandatory && !constrained && !config.comparisons.length
  const modified = JSON.stringify(config) !== JSON.stringify(origin.config)
  const matched = !editing && compatible.find(t=>t.digest===token)
  const bypass = !!compatible.length && !matched && !editing
  const confirmRules = !editing && (permissive || bypass)
  const [notices, setNotices] = useState<string[]>([])
  const heading = useRef<HTMLHeadingElement>(null)
  const problem = config.columns.map(integerProblem).find(Boolean)
  const blocked = editing && (!!problem || config.comparisons.some(rule => comparisonProblem(rule, config.columns)))
  function switchView(edit: boolean) {
    setEditing(edit)
    setAck(false)
    setSearch('')
    setError('')
    // The action buttons sit below up to 64 columns. Start each review at the heading.
    requestAnimationFrame(() => {
      heading.current?.focus({ preventScroll: true })
      heading.current?.scrollIntoView?.({ block: 'start' })
    })
  }
  async function submit() {
    if (busy || blocked || (confirmRules && !ack)) return
    setError('')
    setBusy(true)
    try {
      if (editing) {
        const clean = { ...config, columns: config.columns.map(c => ({ ...c,
          markers: c.markers?.filter(Boolean), allowed: c.allowed?.filter(Boolean) })) }
        const saved = await (await request(path + '/schema', 'PUT', undefined,
          { config_digest: token, config: clean })).json()
        // Normalize default values from the server without losing the copy/edit distinction.
        if (!modified) setOrigin({...origin, config:saved.config})
        setToken(saved.config_digest)
        setConfig(saved.config)
        switchView(false)
      } else {
        await request(path + '/start?config_digest=' + token, 'POST')
        started()
      }
    } catch (e) {
      setError(problemText(e))
    } finally { setBusy(false) }
  }
  if (review.frozen) return <details className="card frozen"><summary>Confirmed schema · {config.columns.length} columns</summary>
    <Saved config={config} /><p>Configuration SHA-256</p><code>{token}</code>
    {review.reconciliation && <SaveRules config={config} />}
  </details>
  return <form className="card schema" onSubmit={e => { e.preventDefault(); void submit() }}>
    <fieldset disabled={busy}>
      <div className="card-heading"><h2 ref={heading} tabIndex={-1}>{editing ? 'Column settings' : 'Review schema'}</h2>
        <span>{config.columns.length} columns</span></div>
      <div className="rule-state" aria-live="polite">
        <strong>{origin.label}{modified && ' · Modified'}</strong>
        <span>{mandatory} mandatory including {config.business_key?.length ?? 0} key field{config.business_key?.length === 1 ? '' : 's'} · {constrained} with limits or categories · {config.comparisons.length} comparison{config.comparisons.length === 1 ? '' : 's'}</span>
        {matched ? <span>Saved settings match {matched.label}.</span> :
          compatible.length > 0 && <span>{compatible.length} compatible template version{compatible.length === 1 ? '' : 's'} available · {compatible[0]!.label}</span>}
        {origin.label.startsWith('Copied') && <span>Rules copied into this draft. Review any changes before processing.</span>}
      </div>
      {editing ? <>
        {review.reconciliation && <RuleCheck path={path} dataset={review.dataset_id}
          copied={(label,next)=>setOrigin({label:'Copied from '+label,config:next})} apply={next => {
          setConfig(next); setSearch(''); setNotices([]); setError('')
        }} />}
        <Identity config={config} change={business_key => { setConfig({ ...config, business_key }); setError('') }} />
        <div className="schema-help">
          <p>Suggestions use the first {review.sample_size} records. {review.skipped} with a different field count skipped.
            Open Rules for a column to set limits, missing values or categories. Compatible rules follow type changes.</p>
          {config.columns.length > 6 && <input aria-label="Find a column" placeholder="Find a column" value={search}
            onChange={e => setSearch(e.target.value)} />}
        </div>
        {config.columns.map((c, i) => !c.name.toLowerCase().includes(search.toLowerCase()) ? null :
          <FieldEditor key={c.name} isKey={config.business_key?.includes(i)} c={c} hint={review.suggestions[i]!} notice={notices[i]}
            update={(next, notes) => {
              if (notes?.length) setNotices(previous => {
                const copy = [...previous]
                copy[i] = notes.join(' ')
                return copy
              })
              setError('')
              setConfig({ ...config, columns: config.columns.map((col, j) => i === j ? next : col) })
            }} />)}
        {!config.columns.some(c => c.name.toLowerCase().includes(search.toLowerCase())) &&
          <p className="notice">No matching columns. Clear the search to show all.</p>}
        {config.columns.length > 1 && <Comparisons config={config}
          change={comparisons => { setError(''); setConfig({ ...config, comparisons }) }} />}
      </> : <>
        {notices.some(Boolean) && <div className="rule-change" role="status">
          <strong>Review recent type and format changes</strong>
          {notices.map((note, i) => note && <p key={i}><strong>{config.columns[i]!.name}</strong> · {note}</p>)}
        </div>}
        <Saved config={config} />
        {review.dataset_id && <RuleCheck key={token} path={path} dataset={review.dataset_id} />}
        {review.reconciliation && <SaveRules config={config} />}
        {confirmRules && <div className="rule-change">
          {bypass && <p>No compatible template matches this draft. Saving a template does not apply it. Edit the schema to copy one.</p>}
          {permissive && <p>All fields are optional. Types and formats still apply, but missing values can pass.</p>}
          <label className="check"><input type="checkbox" checked={ack} onChange={e=>setAck(e.target.checked)}/>
            Use these settings intentionally</label>
        </div>}
        <p className="notice">Saved. Starting freezes these rules. To change them later, upload a new file.</p>
      </>}
      {(problem || error) && <Feedback message={problem || error} />}
      <div className="schema-actions">
        {!editing && <button type="button" className="button"
          onClick={() => switchView(true)}>Edit schema</button>}
        <button className="button primary" type="submit" disabled={blocked || (confirmRules && !ack)}>{busy ? 'Working…' :
          editing ? 'Save & review schema' : 'Confirm & start processing'}</button>
      </div>
    </fieldset>
  </form>
}

export function SchemaPanel({ path, draft, started }: { path: string; draft: boolean; started: () => void }) {
  const { data, feedback } = useData<Review>(path + '/schema', draft ? 0 : 1)
  if (feedback || !data) return feedback
  if (data.frozen !== !draft) return <Feedback message="Import state changed. Reload to see the latest status." />
  return <>
    <p className="dataset-link">{data.dataset_id ? <a className="text-link" href={'#/datasets/'+data.dataset_id}>
      {data.dataset_name && data.dataset_name+' · '}View dataset history →</a> : 'Independent import'}</p>
    <Editor review={data} path={path} started={started} />
  </>
}
