export type Workspace = { id: string; created_at: string; expires_at: string }
export type Problem = 'storage' | 'offline' | 'expired' | 'unexpected' | 'cookies'

export class ConnectionError extends Error {
  constructor(public problem: Problem) { super(problem) }
}

async function request(path: string, method = 'GET'): Promise<Response> {
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), 8000)
  try {
    const response = await fetch('/api/v1' + path, {
      method,
      credentials: 'same-origin',
      headers: { 'X-DQP-Request': '1' },
      signal: controller.signal,
      cache: 'no-store',
    })
    if (response.status === 401) throw new ConnectionError('expired')
    if (response.status === 503) throw new ConnectionError('storage')
    if ([502, 504].includes(response.status)) throw new ConnectionError('offline')
    if (!response.ok) throw new ConnectionError('unexpected')
    return response
  } catch (error) {
    if (error instanceof ConnectionError) throw error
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

export async function revoke() {
  await request('/session', 'DELETE')
}
