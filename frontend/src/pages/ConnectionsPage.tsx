import { Database, Pencil, Plus, PlugZap, Table2, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Check, Empty, Field, IconButton, Loaded, Modal, Notice, Page, StatusBadge } from '@/components/ui'
import { useFeedback } from '@/contexts/FeedbackContext'
import { useAction, useProjectData, useProjectId } from '@/hooks/useApi'
import { api } from '@/services/api'
import { ago, DB_LABELS } from '@/services/format'
import type { Connection, ConnectionOptions, DbType, TestResult } from '@/types'

const PORTS: Record<DbType, string> = { mssql: '', mysql: '3306', postgresql: '5432', sqlite: '' }

interface Form {
  id?: number; name: string; db_type: DbType; host: string; port: string; database: string; username: string
  password: string; passwordTouched: boolean; hadPassword: boolean; options: ConnectionOptions
}
const BLANK: Form = {
  name: '', db_type: 'mssql', host: 'localhost', port: '', database: '', username: '', password: '',
  passwordTouched: false, hadPassword: false, options: { encrypt: true },
}

function toBody(f: Form) {
  const sqlite = f.db_type === 'sqlite'
  return {
    name: f.name, db_type: f.db_type, database: f.database, options: f.options,
    host: sqlite ? '' : f.host, port: sqlite || !f.port ? null : Number(f.port), username: sqlite ? '' : f.username,
    password: f.passwordTouched || !f.id ? f.password : null,
  }
}

function ConnectionForm({ initial, onClose }: { initial: Form; onClose: () => void }) {
  const navigate = useNavigate()
  const projectId = useProjectId()
  const { toast } = useFeedback()
  const [form, setForm] = useState(initial)
  const [result, setResult] = useState<TestResult | null>(null)
  const set = (change: Partial<Form>) => { setForm({ ...form, ...change }); setResult(null) }
  const option = (change: ConnectionOptions) => set({ options: { ...form.options, ...change } })

  const test = useAction((base, f: Form) => api.post<TestResult>(`${base}/connections/test`, { ...toBody(f), connection_id: f.id ?? null }), { onSuccess: setResult })
  const save = useAction(async (base, f: Form) => {
    const saved = f.id
      ? await api.put<Connection>(`${base}/connections/${f.id}`, toBody(f))
      : await api.post<Connection>(`${base}/connections`, toBody(f))
    // From here the connection is saved, so a failed import or test must not look like a failed save.
    const importing = !saved.schema_synced_at
    try {
      if (importing) await api.post(`${base}/connections/${saved.id}/schema/refresh`)
      else {
        const check = await api.post<TestResult>(`${base}/connections/${saved.id}/test`)
        if (!check.ok) return { id: saved.id, imported: false, problem: check.message }
      }
      return { id: saved.id, imported: importing, problem: '' }
    } catch (error) {
      return { id: saved.id, imported: false, problem: (error as Error).message }
    }
  }, {
    onSuccess: ({ id, imported, problem }) => {
      onClose()
      if (problem) toast(`Connection saved, but the database could not be read: ${problem}`, 'bad')
      else toast(imported ? 'Connected and schema imported' : 'Connection saved')
      if (imported) navigate(`/p/${projectId}/schema?c=${id}`)
    },
  })

  const { db_type: type, options } = form
  const windows = type === 'mssql' && !!options.windows_auth
  function submit(event: FormEvent) {
    event.preventDefault()
    const wantsTest = ((event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null)?.value === 'test'
    if (wantsTest) test.mutate(form)
    else save.mutate(form)
  }

  return (
    <Modal title={form.id ? 'Edit connection' : 'New connection'} onClose={onClose}
      footer={<>
        <Button type="submit" form="connection-form" value="test" icon={PlugZap} busy={test.isPending}>Test connection</Button>
        <Button type="submit" form="connection-form" value="save" variant="primary" busy={save.isPending}>Save connection</Button>
      </>}>
      <form id="connection-form" onSubmit={submit} className="grid gap-4 sm:grid-cols-6">
        <Field label="Connection name" className="sm:col-span-3">
          <input className="input" required maxLength={120} value={form.name} onChange={(e) => set({ name: e.target.value })} placeholder="Production replica" />
        </Field>
        <Field label="Database type" className="sm:col-span-3">
          <select className="input" value={type} onChange={(e) => { const next = e.target.value as DbType; set({ db_type: next, port: PORTS[next], options: next === 'mssql' ? { encrypt: true } : {} }) }}>
            {Object.entries(DB_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
        {type === 'sqlite' ? (
          <Field label="Database file" className="sm:col-span-6" hint="Full path on the computer that runs the QueryCraft server.">
            <input className="input font-mono" required value={form.database} onChange={(e) => set({ database: e.target.value })} placeholder="D:\data\voters.db" />
          </Field>
        ) : <>
          <Field label="Host" className="sm:col-span-4" hint={type === 'mssql' ? 'For a named instance use HOST\\SQLEXPRESS.' : undefined}>
            <input className="input" required value={form.host} onChange={(e) => set({ host: e.target.value })} />
          </Field>
          <Field label="Port" className="sm:col-span-2" hint={type === 'mssql' ? 'Leave empty for automatic.' : undefined}>
            <input className="input" type="number" min={1} max={65535} value={form.port} onChange={(e) => set({ port: e.target.value })} />
          </Field>
          <Field label="Database name" className="sm:col-span-6">
            <input className="input" required value={form.database} onChange={(e) => set({ database: e.target.value })} />
          </Field>
          {type === 'mssql' && <div className="sm:col-span-6"><Check label="Use Windows authentication" checked={windows} onChange={(v) => option({ windows_auth: v })} /></div>}
          {!windows && <>
            <Field label="Username" className="sm:col-span-3" hint="Use a login that can only read.">
              <input className="input" required autoComplete="off" value={form.username} onChange={(e) => set({ username: e.target.value })} />
            </Field>
            <Field label="Password" className="sm:col-span-3" hint={form.hadPassword ? 'Leave empty to keep the saved password.' : 'Stored encrypted.'}>
              <input className="input" type="password" autoComplete="new-password" value={form.password}
                onChange={(e) => set({ password: e.target.value, passwordTouched: e.target.value !== '' })} />
            </Field>
          </>}
          <fieldset className="space-y-3 rounded-lg border border-line p-4 sm:col-span-6">
            <legend className="px-1 font-medium">Connection options</legend>
            {type === 'mssql' && <>
              <Check label="Encrypt connection" checked={options.encrypt ?? true} onChange={(v) => option({ encrypt: v })} />
              <Check label="Trust the server certificate" hint="Usually needed for a local SQL Server with a self-signed certificate." checked={!!options.trust_server_certificate} onChange={(v) => option({ trust_server_certificate: v })} />
              <Check label="Allow running queries with a login that can modify data" hint="Queries are still limited to validated SELECT statements. A db_datareader login is safer." checked={!!options.allow_write_capable_login} onChange={(v) => option({ allow_write_capable_login: v })} />
            </>}
            {type === 'mysql' && <>
              <Check label="Use SSL" checked={!!options.ssl} onChange={(v) => option({ ssl: v })} />
              {options.ssl && <Field label="CA certificate path (optional)" hint="Without a CA file the connection is encrypted but the server's identity is not checked."><input className="input font-mono" value={options.ssl_ca ?? ''} onChange={(e) => option({ ssl_ca: e.target.value })} /></Field>}
            </>}
            {type === 'postgresql' && (
              <Field label="SSL mode">
                <select className="input" value={options.sslmode ?? ''} onChange={(e) => option({ sslmode: e.target.value })}>
                  <option value="">Prefer (default)</option>
                  {['disable', 'require', 'verify-ca', 'verify-full'].map((m) => <option key={m}>{m}</option>)}
                </select>
              </Field>
            )}
          </fieldset>
        </>}
        {result && <div className="space-y-2 sm:col-span-6" aria-live="polite">
          <Notice tone={result.ok ? 'good' : 'bad'}>{result.message}</Notice>
          {result.warning && <Notice>{result.warning}</Notice>}
        </div>}
      </form>
    </Modal>
  )
}

export function ConnectionsPage() {
  const connections = useProjectData<Connection[]>('/connections')
  const { confirm } = useFeedback()
  const navigate = useNavigate()
  const projectId = useProjectId()
  const [form, setForm] = useState<Form | null>(null)
  const reconnect = useAction((base, id: number) => api.post<TestResult>(`${base}/connections/${id}/test`).then((r) => {
    if (!r.ok) throw new Error(r.message)
    return r
  }), { success: (r) => r.message })
  const remove = useAction((base, id: number) => api.delete(`${base}/connections/${id}`), { success: 'Connection deleted' })

  const edit = (c: Connection) => setForm({
    id: c.id, name: c.name, db_type: c.db_type, host: c.host, port: c.port?.toString() ?? '', database: c.database,
    username: c.username, password: '', passwordTouched: false, hadPassword: c.has_password, options: c.options,
  })
  const add = <Button variant="primary" icon={Plus} onClick={() => setForm(BLANK)}>New connection</Button>

  return (
    <Page title="Connections" description="Databases this project can ask questions about. Passwords are encrypted and never shown again." actions={add}>
      <Loaded query={connections}>
        {(list) => list.length === 0
          ? <div className="card"><Empty icon={Database} title="Connect a database" action={add}>SQL Server, MySQL, PostgreSQL and SQLite are supported. Only table and column names are read when you connect.</Empty></div>
          : <ul className="grid gap-4 xl:grid-cols-2">
              {list.map((c) => (
                <li key={c.id} className="card p-5">
                  <div className="flex items-start gap-3">
                    <div className="min-w-0 flex-1">
                      <h2 className="truncate text-base font-semibold">{c.name}</h2>
                      <p className="truncate text-dim">{DB_LABELS[c.db_type]}, {c.db_type === 'sqlite' ? c.database : `${c.host}${c.port ? `:${c.port}` : ''} / ${c.database}`}</p>
                    </div>
                    <StatusBadge status={c.status} />
                  </div>
                  {c.status === 'failed' && c.status_message && <div className="mt-3"><Notice tone="bad">{c.status_message}</Notice></div>}
                  <div className="mt-4 flex flex-wrap items-center gap-2">
                    <span className="mr-auto text-xs text-dim">{c.table_count} tables, checked {ago(c.last_checked_at)}</span>
                    <Button small icon={PlugZap} busy={reconnect.isPending && reconnect.variables === c.id} onClick={() => reconnect.mutate(c.id)}>Reconnect</Button>
                    <Button small icon={Table2} onClick={() => navigate(`/p/${projectId}/schema?c=${c.id}`)}>Schema</Button>
                    <IconButton icon={Pencil} label={`Edit ${c.name}`} onClick={() => edit(c)} />
                    <IconButton icon={Trash2} danger label={`Delete ${c.name}`} onClick={async () => {
                      if (await confirm({ title: `Delete ${c.name}?`, action: 'Delete connection', danger: true, body: 'Its imported schema and prompts are deleted too. The database itself is not touched.' })) remove.mutate(c.id)
                    }} />
                  </div>
                </li>
              ))}
            </ul>}
      </Loaded>
      {form && <ConnectionForm initial={form} onClose={() => setForm(null)} />}
    </Page>
  )
}
