import type {
  DiscoveredDevice,
  DriverCapabilities,
  LadderCompileResult,
  LadderProgram,
  ReadResult,
  SessionState,
  WriteResult,
} from './types'

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const detail = (data as { detail?: string }).detail || `HTTP ${res.status}`
    throw new Error(detail)
  }
  return data as T
}

export const api = {
  getDrivers: () => request<DriverCapabilities[]>('/api/drivers'),
  discover: () => request<DiscoveredDevice[]>('/api/discover'),
  getSession: () => request<SessionState>('/api/session'),
  connect: (driver: string, params: Record<string, string | number>) =>
    request<SessionState>('/api/session/connect', {
      method: 'POST',
      body: JSON.stringify({ driver, params }),
    }),
  disconnect: () =>
    request<SessionState>('/api/session/disconnect', { method: 'POST' }),
  getPlcInfo: () => request<Record<string, unknown>>('/api/plc/info'),
  getPlcStatus: () => request<Record<string, unknown>>('/api/plc/status'),
  readMemory: (area: string, address: number, count: number) =>
    request<ReadResult>('/api/memory/read', {
      method: 'POST',
      body: JSON.stringify({ area, address, count }),
    }),
  writeMemory: (area: string, address: number, values: number[], dry_run: boolean, confirm: boolean) =>
    request<WriteResult>('/api/memory/write', {
      method: 'POST',
      body: JSON.stringify({ area, address, values, dry_run, confirm }),
    }),
  readBit: (area: string, word: number, bit: number) =>
    request<{ area: string; word: number; bit: number; value: boolean }>('/api/bit/read', {
      method: 'POST',
      body: JSON.stringify({ area, word, bit }),
    }),
  writeBit: (area: string, word: number, bit: number, value: boolean, dry_run: boolean, confirm: boolean) =>
    request<WriteResult>('/api/bit/write', {
      method: 'POST',
      body: JSON.stringify({ area, word, bit, value, dry_run, confirm }),
    }),
  readLadder: (driver: string) =>
    request<LadderProgram>(`/api/ladder/read?driver=${encodeURIComponent(driver)}`),
  compileLadder: (driver: string, program: LadderProgram) =>
    request<LadderCompileResult>('/api/ladder/compile', {
      method: 'POST',
      body: JSON.stringify({ driver, program }),
    }),
  uploadLadder: (driver: string, program: LadderProgram, dry_run: boolean, confirm: boolean) =>
    request<Record<string, unknown>>('/api/ladder/upload', {
      method: 'POST',
      body: JSON.stringify({ driver, program, dry_run, confirm }),
    }),
  pollOperands: (operands: string[]) =>
    request<{ connected: boolean; states: Record<string, boolean> }>('/api/ladder/poll', {
      method: 'POST',
      body: JSON.stringify({ operands }),
    }),
}
