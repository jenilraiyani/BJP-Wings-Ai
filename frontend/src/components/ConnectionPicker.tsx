import { Database } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { Link } from 'react-router-dom'
import { Empty } from '@/components/ui'
import { useProjectData, useProjectId } from '@/hooks/useApi'
import { DB_LABELS } from '@/services/format'
import type { Connection } from '@/types'

/** The selected connection lives in ?c= and is remembered per project. */
export function useConnection() {
  const projectId = useProjectId()
  const [params, setParams] = useSearchParams()
  const query = useProjectData<Connection[]>('/connections')
  const key = `qc-connection-${projectId}`
  const wanted = Number(params.get('c') ?? localStorage.getItem(key))
  const connection = query.data?.find((c) => c.id === wanted) ?? query.data?.[0]
  const select = (id: number) => {
    localStorage.setItem(key, String(id))
    setParams({ c: String(id) }, { replace: true })
  }
  return { query, connection, select }
}

export function ConnectionSelect({ connections, value, onChange, id }: { connections: Connection[]; value?: number; onChange: (id: number) => void; id?: string }) {
  return (
    <select id={id} aria-label="Database" className="input w-auto min-w-52" value={value ?? ''} onChange={(e) => onChange(Number(e.target.value))}>
      {connections.map((c) => <option key={c.id} value={c.id}>{c.name} ({DB_LABELS[c.db_type]})</option>)}
    </select>
  )
}

export function NeedConnection() {
  const id = useProjectId()
  return (
    <Empty icon={Database} title="Connect a database first"
      action={<Link className="font-medium text-blue underline underline-offset-4" to={`/p/${id}/connections`}>Go to Connections</Link>}>
      This page works on the schema of a connected database.
    </Empty>
  )
}
