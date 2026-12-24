import { useEffect, useRef, useState } from 'react'
import { problemText, request } from './api'
import { Feedback, Pager, useData } from './controls'
import './repairs.css'

type Context = { base: string; revision: number; names: string[]; refresh: () => void }
type Edit = { ordinal: number; column: number; value: string; token: string }
type Suggestion = Edit & {
  original: string; field: string; method: string; evidence: string; risk: string
  issue: string; rule: string; remaining: string[]; similarity?: number
}
type Page = {
  limit: number; total: number
  items: (Suggestion | { ordinal: number; reason: string; previous: string })[]
}
type Delta = {
  ordinal: number; method: string; previous: string; outcome: string
  related_ordinal?: number; related_valid_from?: number; issues?: string[]
  changes: { column: number; before: string; after: string }[]
}
type Review = {
  items: Delta[]; preview_digest: string; rules: Record<string, string>
  before: Record<string, number>; after: Record<string, number>
}

function Changes({ items, names, rules }: { items: Delta[]; names: string[]; rules?: Review['rules'] }) {
  return <ol className="repair-changes" aria-label="Affected records" tabIndex={0}>
    {items.map(row => <li key={row.ordinal}>
      <strong>#{row.ordinal} · {row.previous} → {row.outcome}</strong> · {row.method}
      {row.related_ordinal && <> · Matches #{row.related_ordinal} at R{row.related_valid_from}</>}
      {row.changes.map(c => <div key={c.column}>{names[c.column]} <code>{JSON.stringify(c.before)}</code>
        {' → '}<code>{JSON.stringify(c.after)}</code></div>)}
      {row.issues?.map(key => <div key={key}>{rules?.[key]}</div>)}
    </li>)}
  </ol>
}

export function Audit({ path, names }: { path: string; names: string[] }) {
  const { data, feedback } = useData<Delta[]>(path)
  return feedback || (data && <Changes items={data} names={names} />)
}

export function ReviewChanges({ base, revision, names, refresh, edits, reverse, lock }: Context & {
  edits?: Edit[]; reverse?: number; lock?: (locked: boolean) => void
}) {
  const [review, setReview] = useState<Review>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const key = useRef('')
  const count = edits?.length ?? 0
  const root = base + '/repairs'
  async function submit() {
    if (busy) return
    setBusy(true)
    setError('')
    lock?.(true)
    const payload = { revision, edits, reverse }
    try {
      if (review) {
        await request(root+'/approve', 'POST', undefined, { ...payload, preview_digest: review.preview_digest }, key.current)
        refresh()
        return
      }
      const response = await request(root+'/preview', 'POST', undefined, payload)
      key.current = crypto.randomUUID()
      setReview(await response.json())
    } catch (e) {
      if (!review) lock?.(false)
      setError(problemText(e))
    }
    setBusy(false)
  }
  if (revision >= 101) return <p>History is full. No more changes or reversals are available.</p>
  return <div className="review-actions">
    {review && <div className="review-summary" role="region" aria-label="Review changes">
      <h3 role="status">{review.items.length} selected · R{revision} → R{revision + 1}</h3>
      <p>Whole import before and after approval</p>
      <dl>{Object.entries(review.before).map(([label, value]) =>
        <div key={label}><dt>{label}</dt><dd>{value} → {review.after[label]}</dd></div>)}</dl>
      {review.items.some(r=>r.outcome==='duplicate'||r.outcome==='conflict') &&
        <p className="notice">Review new duplicates and conflicts below. These rows will reference an accepted record.</p>}
      <Changes items={review.items} rules={review.rules} names={names} />
      <p>{reverse ? 'Restore every record in this receipt as a new revision.' :
        'Only the listed changes will be saved.'} History stays available. This uses one of {101-revision} remaining approvals.</p>
    </div>}
    {error && <Feedback message={error} />}
    <div className="downloads">
      <button className="button primary" disabled={busy || (!reverse && !count)} onClick={submit}>
        {busy ? (review ? 'Saving…' : 'Checking…') : review ?
          (error ? 'Retry approval' : reverse ? 'Confirm reversal' : 'Approve ' + count + (count === 1 ? ' repair' : ' repairs')) :
          reverse ? 'Preview reversal R' + reverse : 'Preview selected (' + count + ')'}
      </button>
      {review && <button className="button" disabled={busy} onClick={() => {
        if (error) { window.location.reload(); return }
        setReview(undefined); lock?.(false)
      }}>{error ? 'Reload import' : 'Discard preview'}</button>}
    </div>
  </div>
}

type Choice = { selected?: boolean; replacement?: string; dismissed?: boolean; row?: Suggestion }
const all = { method:'', field:'', rule:'', state:'' }

function GroupRows({summary,children,small}: {summary:string; children:()=>React.ReactNode;small:boolean}) {
  const [open,setOpen] = useState(small)
  return <details open={open} onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>{summary}</summary>
    {(small || open) && children()}
  </details>
}

function Suggestions({ context }: { context: Context }) {
  const [offset,change] = useState(0)
  const [lookup,find] = useState('')
  const [input,type] = useState('')
  const [filters,filter] = useState(all)
  const [onlySelected,showSelected] = useState(false)
  const [choices, setChoices] = useState<Record<number, Choice>>({})
  const [locked, setLocked] = useState(false)
  const [limitError,warn] = useState('')
  const { data, feedback } = useData<Page>(context.base+'/repairs?revision='+context.revision+
    (lookup ? '&ordinal='+lookup : '&offset='+offset))
  const chosen = Object.values(choices).flatMap(c=>c.selected && c.row ? [c.row] : [])
  const dirty = locked || chosen.length>0 || Object.values(choices).some(c=>c.replacement!==undefined)
  useEffect(()=>{
    if (!dirty) return
    function guard(e:BeforeUnloadEvent) { e.preventDefault(); e.returnValue = true }
    window.addEventListener('beforeunload',guard)
    return ()=>window.removeEventListener('beforeunload',guard)
  },[dirty])
  const edits = chosen.map(({ordinal,column,value,token})=>({
    ordinal,column,value:choices[ordinal]?.replacement ?? value,token,
  }))
  function update(rows: Suggestion[], patch: Choice) {
    const next = { ...choices }
    for (const row of rows) {
      const choice = { ...next[row.ordinal], ...patch }
      next[row.ordinal] = { ...choice, row:choice.selected ? row : undefined }
    }
    if (Object.values(next).filter(c=>c.selected).length>200) {
      warn('The selection would exceed 200 records. Clear some choices before adding the group.')
      return
    }
    warn('')
    setChoices(next)
  }
  function reset() { filter(all); showSelected(false); find(''); type('') }
  const items = onlySelected ? chosen : data?.items ?? []
  const options = items.filter((r):r is Suggestion=>!('reason' in r))
  const groups = new Map<string, Suggestion[]>()
  const manual = []
  for (const row of items) {
    const c = choices[row.ordinal]
    const state = 'reason' in row ? 'Manual review' : c?.selected ? 'Selected' : c?.dismissed ? 'Dismissed' : 'Pending'
    if (filters.state && state !== filters.state) continue
    if ('reason' in row) {
      if (!filters.method && !filters.field && !filters.rule) manual.push(row)
      continue
    }
    if (filters.method && filters.method!==row.method || filters.field && filters.field!==row.field ||
      filters.rule && filters.rule!==row.rule) continue
    const key = JSON.stringify([row.rule, row.column, row.method, row.original, row.value, row.evidence])
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key)!.push(row)
  }
  return <div className="repair-page" data-unsaved={dirty || undefined}>
    {!locked && <>
      <p><strong>{options.length} suggestion{options.length === 1 ? '' : 's'} · {items.length-options.length} for manual review</strong> {onlySelected ? 'in selection' : lookup ? 'in lookup' : 'on this page'} before filters.
        Preview checks the entire selection together for duplicates and conflicts.</p>
      <form className="repair-find" onSubmit={e=>{e.preventDefault();filter(all);showSelected(false);find(String(Number(input)))}}>
        <label>Record number<input required type="number" min="1" max="10000" placeholder="1–10,000"
          value={input} onChange={e=>type(e.target.value)}/></label>
        <button className="button">Find across pages</button>
        <button type="button" className="text-link" onClick={reset}>Reset filters</button>
        <button type="button" className="text-link" disabled={!chosen.length && !onlySelected}
          onClick={()=>{filter(all);showSelected(!onlySelected)}}>{onlySelected?'Back to page':'Show selected ('+chosen.length+')'}</button>
      </form>
      <div className="repair-filters">
        {(['method','field','rule','state'] as const).map((key,i)=><label key={key}>
          {['Method','Column','Issue','Review state'][i]}
          <select value={filters[key]} onChange={e=>filter({...filters,[key]:e.target.value})}>
            <option value="">All</option>
            {(key==='state' ? ['Pending','Selected','Dismissed','Manual review'] :
              Array.from(new Set(options.map(r=>r[key])))).map(v=><option key={v} value={v}>
              {key==='rule'? options.find(r=>r.rule===v)?.issue : v}</option>)}
          </select></label>)}
      </div>
      <p className="scope">Filters apply to this view. Selections and edits stay across pages until you leave this import.
        Up to 200 selected per approval, 128 KiB request and 512 KiB of revised fields.</p>
      {!lookup && !onlySelected && data && <Pager change={n=>{reset();change(n)}} offset={offset} limit={data.limit} total={data.total} />}
      {!onlySelected && feedback}
      {limitError && <Feedback message={limitError}/>}
    </>}
    <ReviewChanges {...context} edits={edits} lock={setLocked} />
    <div hidden={locked}>
      {!feedback && !groups.size && !manual.length && <p role="status">{lookup && !items.length ?
        'No unresolved record #'+lookup+' at this revision.' : 'No records match this view.'}</p>}
      {Array.from(groups, ([key, rows]) => {
        const example = rows[0]!
        const eligible = rows.filter(r => !choices[r.ordinal]?.dismissed)
        const checked = eligible.filter(r => choices[r.ordinal]?.selected).length
        return <section className="repair-group" key={key}>
          <div className="repair-heading">
            <h3>{example.field} · <code>{JSON.stringify(example.original)}</code> → <code>{JSON.stringify(example.value)}</code></h3>
            {rows.length > 1 && <button className="button" disabled={!eligible.length}
              onClick={() => update(eligible, { selected: checked !== eligible.length })}>
              {checked && checked === eligible.length ? 'Clear group' : 'Select group'} ({eligible.length})</button>}
          </div>
          <p>{example.issue} {example.evidence}</p>
          <p><strong>{example.risk}</strong> · {example.method === 'bean-trees-v1'
            ? 'Extra Trees v1 · Dry Bean only. The predicted variety can be wrong.'
            : 'Rule-based · '+example.method}
            {example.similarity !== undefined && ' · Spelling similarity '+example.similarity.toFixed(3)+' on a 0–1 scale.'}</p>
          <GroupRows key={String(!!lookup)+String(onlySelected)} small={rows.length<=8}
            summary={checked+' of '+rows.length+' selected · Inspect or edit from #'+example.ordinal}>
            {()=><div className="repair-options">
              {rows.map(row => {
                const choice = choices[row.ordinal]
                const edited = choice?.replacement !== undefined && choice.replacement !== row.value
                return <div key={row.ordinal}>
                  <label><input type="checkbox" checked={!!choice?.selected} disabled={choice?.dismissed}
                    onChange={e => update([row], { selected: e.target.checked })} /> Select #{row.ordinal}</label>
                  <span>{choice?.dismissed ? 'Dismissed' : edited ? 'Edited · preview to validate' :
                    row.remaining.length ? row.remaining.length+' other findings' : 'Passes validation'}</span>
                  <button className="text-link" onClick={() => update([row], {selected: false, dismissed: !choice?.dismissed})}>
                    {choice?.dismissed ? 'Restore' : 'Dismiss'} #{row.ordinal}</button>
                  {choice?.selected && <label>Replacement for #{row.ordinal}
                    <textarea maxLength={4096} rows={1} value={choice.replacement ?? row.value}
                      onChange={e => update([row], { replacement: e.target.value })} /></label>}
                </div>
              })}
            </div>}
          </GroupRows>
        </section>
      })}
      {manual.length > 0 && <details className="repair-group" open={!!lookup || filters.state==="Manual review"}>
        <summary>Manual investigation ({manual.length})</summary>
        <p>Inspect the record under Records to make a manual correction where eligible.</p>
        {manual.map(row => <p key={row.ordinal}>#{row.ordinal} · {row.previous} · {row.reason}</p>)}
      </details>}
      {edits.length > 0 && <button className="text-link" onClick={e =>
        e.currentTarget.closest('.repair-page')?.querySelector<HTMLButtonElement>('button.primary')?.focus()}>Go to preview selection</button>}
    </div>
  </div>
}

export function Repairs(props: Context & { unresolved: number }) {
  const [open, setOpen] = useState(false)
  const [visited,visit] = useState(false)
  if (!props.unresolved) return null
  return <section className="card repairs" id="repairs" tabIndex={-1}>
    <div className="card-heading">
      <h2>Repair review · {props.unresolved} unresolved</h2>
      {props.revision >= 101 ? <span>History is full. No more changes or reversals are available.</span> :
        <button className="button" aria-expanded={open} onClick={() => {visit(true);setOpen(!open)}}>
          {open ? 'Close suggestions' : 'Review repair suggestions'}</button>}
    </div>
    {visited && <div hidden={!open}><Suggestions key={props.revision} context={props}/></div>}
  </section>
}
