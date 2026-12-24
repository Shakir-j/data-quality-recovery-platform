export type Workspace = { id: string; created_at: string; expires_at: string }

let activeUntil = Date.now() + 120000
if (import.meta.env.PROD) {
  for (const event of ['pointerdown', 'keydown', 'visibilitychange', 'wheel']) {
    document.addEventListener(event, () => { activeUntil = Date.now() + 120000 }, { passive: true })
  }
}
export const paused = () => document.hidden || (import.meta.env.PROD && Date.now() > activeUntil)
export type Problem = 'storage' | 'offline' | 'expired' | 'unexpected' | 'cookies' | 'changed'

export class ConnectionError extends Error {
  constructor(public problem: Problem) { super(problem) }
}

export async function request(path: string, method = 'GET', upload?: { file: File; key: string }, json?: object, receipt?: string): Promise<Response> {
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), import.meta.env.PROD ? 90000 : upload ? 30000 : 10000)
  try {
    const response = await fetch('/api/v1' + path, {
      method,
      credentials: 'same-origin',
      headers: { 'X-DQP-Request': '1', ...(receipt ? { 'Idempotency-Key': receipt } : {}), ...(json ? { 'Content-Type': 'application/json' } : {}), ...(upload ? { 'Content-Type': upload.file.name.toLowerCase().endsWith('.json') ? 'application/json' : 'text/csv', 'Idempotency-Key': upload.key } : {}) },
      body: json ? JSON.stringify(json) : upload?.file,
      signal: controller.signal,
      cache: 'no-store',
    })
    if (response.status === 401) throw new ConnectionError('expired')
    if (response.status === 404) throw new ApiError('This import is unavailable in the current workspace. Return to import history or upload a new copy.')
    if (response.status === 412) throw new ConnectionError('changed')
    if (response.status === 503 && !upload) {
      if (response.headers.get('Retry-After')) throw new ApiError('Downloads are busy. Try again in a few seconds.')
      throw new ConnectionError('storage')
    }
    if ([502, 504].includes(response.status)) throw new ConnectionError('offline')
    if (!response.ok) {
      const data = await response.json().catch(() => null)
      throw new ApiError(data?.error?.message || 'The request failed. Try again.')
    }
    return response
  } catch (error) {
    if (error instanceof ConnectionError || error instanceof ApiError) throw error
    throw new ConnectionError('offline')
  } finally {
    window.clearTimeout(timer)
  }
}

export async function connect(resume: boolean): Promise<Workspace> {
  await request('/health/ready')
  const response = await request('/session', resume ? 'GET' : 'POST')
  if (response.status === 201) {
    // A browser may reject Set-Cookie even when creation succeeds.
    try {
      return await (await request('/session')).json()
    } catch (error) {
      if (error instanceof ConnectionError && error.problem === 'expired') {
        throw new ConnectionError('cookies')
      }
      throw error
    }
  }
  return response.json()
}

export async function revoke(workspaceId: string) {
  await request('/session?workspace_id=' + workspaceId, 'DELETE')
}

export class ApiError extends Error {}

export const workspaceChanged = 'Workspace changed in another tab. Reload before continuing.'

export function problemText(error: unknown) {
  if (error instanceof ApiError) return error.message
  if (error instanceof ConnectionError && error.problem === 'changed') return workspaceChanged
  if (error instanceof ConnectionError && error.problem === 'expired') return 'Session expired. Reload to open a new workspace.'
  return 'Connection lost. Check the connection and try again.'
}

export type ImportItem = {
  processor?: string; duplicates?: number; conflicts?: number; revision?: number
  completed_at?: string | null; finding_count?: number | null
  analysis_status?: string | null; flagged?: number | null; insufficient?: boolean
  id: string; filename: string; created_at: string; byte_count: number; total: number
  status: 'preview' | 'queued' | 'running' | 'interrupted' | 'completed' | 'failed'
  checkpoint: number; processed: number; rejected: number; attempt: number; error: string | null
}
export type ImportDetail = ImportItem & { columns: string[]; preview: string[][]; fingerprint: string; processor?: string; parser?: string; config_digest?: string | null; attempt_limit?: number; revision?: number }
export type ResultRow = { ordinal: number; fields: string[]; outcome: string; value_types?: string[]; empty_cells: number; related_ordinal?: number; related_valid_from?: number }
export type Page<T> = { items: T[]; total: number }
