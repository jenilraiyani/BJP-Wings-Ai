import type { DbType, ProviderType } from '@/types'

export const DB_LABELS: Record<DbType, string> = {
  mssql: 'SQL Server', mysql: 'MySQL', postgresql: 'PostgreSQL', sqlite: 'SQLite',
}
export const PROVIDER_LABELS: Record<ProviderType, string> = {
  gemini: 'Google Gemini', openai: 'OpenAI-compatible', ollama: 'Ollama', huggingface: 'Hugging Face (local)',
  custom_pytorch: 'Custom PyTorch',
}

export const percent = (value: number | null | undefined) =>
  value === null || value === undefined ? 'Not measured' : `${Math.round(value * 1000) / 10}%`

export const duration = (ms: number) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`)

export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })

export function ago(iso: string | null): string {
  if (!iso) return 'never'
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 1440) return `${Math.round(minutes / 60)} h ago`
  return dateTime(iso)
}

export const isActive = (status: string) => status === 'queued' || status === 'running'

export async function readJsonFile(file: File): Promise<unknown> {
  try {
    return JSON.parse(await file.text())
  } catch {
    throw new Error('This file is not valid JSON.')
  }
}
