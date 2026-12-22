import { createContext, useContext, useEffect, useState } from 'react'
import { problemText, request } from './api'

export const pages = (n: number) => n.toLocaleString('en-US')

export const WorkspaceScope = createContext<string | undefined>(undefined)

// A second tab can replace the session cookie while a reviewed template is still open.
export function useCatalog(path: string) {
  const id = useContext(WorkspaceScope)
  return id ? path + '?workspace_id=' + id : path
}

export function Feedback({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="notice problem" role="alert">{message}
    {retry && <button type="button" className="text-link" onClick={retry}>Try again</button>}</div>
}


export function Pager({ offset, total, limit, change }: {
  offset: number; total: number; limit: number; change: (next: number) => void
}) {
  if (total <= limit) return null
  return <div className="pager">
    <span>{pages(offset + 1)}–{pages(Math.min(offset + limit, total))} of {pages(total)}</span>
    <button className="button" disabled={!offset} onClick={() => change(offset - limit)}>Previous</button>
    <button className="button" disabled={offset + limit >= total} onClick={() => change(offset + limit)}>Next</button>
  </div>
}

export function useData<T>(path: string, revision = 0, poll?: (data: T) => boolean) {
  const [value, setValue] = useState<{ path: string; data: T }>()
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let live = true
    let timer: number | undefined
    async function load() {
      setError('')
      try {
        const data: T = await (await request(path)).json()
        if (!live) return
        setValue({ path, data })
        if (poll?.(data)) timer = window.setTimeout(load, 1200)
      } catch (problem) {
        if (live) setError(problemText(problem))
      }
    }
    void load()
    return () => { live = false; window.clearTimeout(timer) }
  }, [path, revision, attempt, poll])
  const retry = () => setAttempt(n => n + 1)
  const data = value?.path === path ? value.data : undefined
  const feedback = error ? <Feedback message={error} retry={retry} /> :
    !data ? <p className="waiting" role="status">Loading…</p> : null
  return { data, feedback, retry }
}
