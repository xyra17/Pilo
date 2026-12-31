export class ApiError extends Error {
  constructor(
    message: string,
    public code: number,
    public detail: unknown,
  ) {
    super(message)
  }
}
export async function readFailure(response: Response) {
  const detail = (await response.json().catch(() => ({}))).detail
  return new ApiError(
    (typeof detail === 'string' ? detail : detail?.message) || '没有完成，请稍后重试',
    response.status,
    detail,
  )
}
export async function request(path: string, method = 'GET', data?: unknown, signal?: AbortSignal) {
  const form = data instanceof FormData
  let response: Response
  try {
    response = await fetch('/api' + path, {
      method,
      headers: {
        'X-Pilo': '1',
        ...(!form && data !== undefined ? { 'Content-Type': 'application/json' } : {}),
      },
      body: data === undefined ? undefined : form ? data : JSON.stringify(data),
      cache: 'no-store',
      signal,
    })
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e
    throw new ApiError('暂时连不上这台 Mac 上的 Pilo，请检查本机服务。', 0, null)
  }
  if (!response.ok) throw await readFailure(response)
  return response
}
export async function api<T = unknown>(
  path: string,
  method = 'GET',
  data?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const res = await request(path, method, data, signal)
  return res.status === 204 ? (undefined as T) : res.json()
}
export async function post<T = unknown>(path: string, data?: unknown, signal?: AbortSignal) {
  return api<T>(path, 'POST', data, signal)
}
export const errorText = (e: unknown) => (e instanceof Error ? e.message : '操作没有完成，请重试')
export function saveBlob(blob: Blob, name: string) {
  const file = document.createElement('a')
  file.href = URL.createObjectURL(blob)
  file.download = name
  document.body.appendChild(file)
  file.click()
  file.remove()
  setTimeout(() => URL.revokeObjectURL(file.href), 15000)
}
export function localDate(d = new Date()) {
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
}
export function localTime(d: Date) {
  return localDate(d) + 'T' + d.toTimeString().slice(0, 5)
}
export function dateLabel(v: string, withTime = true) {
  if (!v) return ''
  const d = new Date(v),
    today = new Date(),
    prev = new Date()
  prev.setDate(today.getDate() - 1)
  if (!v.includes('T')) return v.replaceAll('-', '.')
  return (
    (localDate(d) === localDate()
      ? '今天'
      : localDate(d) === localDate(prev)
        ? '昨天'
        : d.toLocaleDateString('zh-CN', {
            ...(d.getFullYear() !== today.getFullYear() ? ({ year: 'numeric' } as const) : {}),
            month: 'short',
            day: 'numeric',
          })) + (withTime ? ' ' + d.toTimeString().slice(0, 5) : '')
  )
}
export function modelLabel(id: string) {
  return id
    .replace('cloud:', '')
    .replace(/^qwen/i, 'Qwen')
    .replace(/:(\d+(?:\.\d+)?)b$/i, ' $1B')
}
export function downloadText(name: string, text: string) {
  saveBlob(new Blob([text], { type: 'text/plain;charset=utf-8' }), name)
}
export function awake(value: string) {
  return !!value && Date.parse(value) > Date.now()
}
