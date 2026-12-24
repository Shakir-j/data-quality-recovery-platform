import type { ImportItem } from './api'
import { Icon } from './Icon'

export type Service = { worker: 'recent' | 'busy' | 'stale' | 'unavailable' | 'unknown' }
const description = {
  recent: 'Worker online', busy: 'Worker busy · analysis lease', stale: 'Worker signal stale', unavailable: 'Worker unavailable', unknown: 'Worker unverified',
}

export function Operations({ items, service, full }: {items: ImportItem[]; service?: Service; full: boolean}) {
  const worker = service?.worker ?? 'unknown'
  const count = (status: string) => items.filter(r => r.status === status).length
  const completed = items.filter(r => r.status === 'completed' && r.completed_at)
  const last = completed.map(r => Date.parse(r.completed_at!)).sort((a,b)=>b-a)[0]
  const elapsed = completed.map(r=>Date.parse(r.completed_at!)-Date.parse(r.created_at))
    .filter(ms=>ms>=0).sort((a,b)=>a-b)
  const retries = items.reduce((s,r) => s+Math.max(0,r.attempt-1),0)
  const active = count('running')
  const queue = count('queued')
  const caption = <span className={'pulse '+worker}><Icon name="pulse" size={17}/>{description[worker]}</span>
  if (!full) return <a href="#/operations" className="ops-line">
    {caption}<span>{queue} queued · {active} running</span><b>Operations <Icon name="right" size={14}/></b>
  </a>
  return <section className="card operations" aria-label="Service status">
    <div className="service-line"><span><Icon name="check"/> API reachable</span>
      <span><Icon name="database"/> Database ready</span>{caption}</div>
    <p className="scope">Last successful workspace read. The worker signals from its processing loop.
      After 20 seconds without progress, a claimed analysis can show busy for up to 90 seconds from claim.
      This view refreshes while active.</p>
    {worker !== 'recent' && worker !== 'busy' && <p role="status" className="notice">Processing may be delayed.
      Check the worker and database. Avoid resubmitting an import while a job is pending.</p>}
    <dl>{[['Queued',queue],['Running',active],['Interrupted',count('interrupted')],['Failed',count('failed')],
      ['Completed',count('completed')],['Retries',retries]].map(([label,value]) =>
        <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    <p>Last successful import · {last ? new Date(last).toLocaleString() : 'No completion recorded'}</p>
    {!!elapsed.length && <p className="scope">Upload to completion · {elapsed.length} completed · includes draft review, queueing and retries.
      {elapsed.length>=5 && ' Mean '+(elapsed.reduce((n,m)=>n+m,0)/elapsed.length/1000).toFixed(1)+' s.'}
      {elapsed.length>=20 && ' P95 '+(elapsed[Math.ceil(.95*elapsed.length)-1]!/1000).toFixed(1)+' s.'}</p>}
    <p className="scope">Import jobs only. Retries count additional attempts, including recovered jobs. Drafts have no job.</p>
    <a className="text-link" href="#/recovery">Review recovery history →</a>
  </section>
}
