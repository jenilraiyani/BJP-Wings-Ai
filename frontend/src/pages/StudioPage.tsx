import {
  ArrowUp, Bookmark, BookmarkCheck, CircleCheck, CircleDashed, CircleX, Copy, Download, Eye, MessageSquareCode, PanelLeft, Pencil, Play, Plus,
  RefreshCw, ScrollText, ShieldCheck, Table2,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { NeedConnection, useConnection } from '@/components/ConnectionPicker'
import { SqlEditor, SqlView } from '@/components/Sql'
import { Badge, Button, Check, Field, IconButton, Loaded, Notice, StatusBadge } from '@/components/ui'
import { useFeedback } from '@/contexts/FeedbackContext'
import { useAction, useProjectData, useProjectId } from '@/hooks/useApi'
import { api, saveFile } from '@/services/api'
import { DB_LABELS, duration, PROVIDER_LABELS } from '@/services/format'
import type { Connection, ExecutionResult, HistoryEntry, Model, Prompt, Schema, ValidationReport } from '@/types'

// Keeps each conversation while the user visits other pages. Cleared on reload; history stays on the server.
const conversations = new Map<string, HistoryEntry[]>()
const MAX_HISTORY_TURNS = 5

const CHECKS: [keyof ValidationReport['checks'], string][] = [
  ['syntax', 'SQL syntax'], ['single_statement', 'One statement only'], ['read_only', 'Read-only'], ['schema', 'Tables and columns exist'],
]

function ResultTable({ result }: { result: ExecutionResult }) {
  return (
    <div>
      <p className="px-4 py-2.5 text-xs text-dim">{result.row_count} rows in {duration(result.elapsed_ms)}{result.truncated && '. More rows exist; only the first ones are shown.'}</p>
      {result.rows.length > 0 && <div className="max-h-96 overflow-auto border-t border-line">
        <table className="table-base">
          <thead className="sticky top-0 bg-raised"><tr>{result.columns.map((c, i) => <th key={i}>{c}</th>)}</tr></thead>
          <tbody>{result.rows.map((row, i) => <tr key={i}>{row.map((v, n) => <td key={n} className="max-w-80 truncate font-mono text-xs" title={v === null ? 'NULL' : String(v)}>{v === null ? <span className="text-dim italic">NULL</span> : String(v)}</td>)}</tr>)}</tbody>
        </table>
      </div>}
    </div>
  )
}

function Answer({ entry, connection, onChange, onRegenerate, busy }: { entry: HistoryEntry; connection: Connection; onChange: (e: HistoryEntry) => void; onRegenerate: () => void; busy: boolean }) {
  const { toast, confirm } = useFeedback()
  const [editing, setEditing] = useState(false)
  const [sql, setSql] = useState(entry.sql)
  const [result, setResult] = useState<ExecutionResult | null>(null)
  const changed = sql.trim() !== entry.sql.trim()

  const validate = useAction((base, _: void) => api.post<ValidationReport>(`${base}/query/validate`, { connection_id: connection.id, sql, history_id: entry.id }), {
    success: (r) => (r.valid ? 'SQL is valid' : undefined),
    onSuccess: (validation) => {
      onChange({ ...entry, sql: sql.trim(), validation, status: validation.valid ? 'valid' : 'invalid', edited: entry.edited || changed })
      setResult(null)
      if (validation.valid) setEditing(false)
    },
  })
  const execute = useAction((base, _: void) => api.post<ExecutionResult>(`${base}/query/execute`, { connection_id: connection.id, sql: entry.sql, history_id: entry.id, confirm: true }), { onSuccess: setResult })
  const save = useAction((base, saved: boolean) => api.patch<HistoryEntry>(`${base}/history/${entry.id}`, { saved }), { success: (e) => (e.saved ? 'Query saved' : 'Removed from saved queries'), onSuccess: (e) => onChange({ ...entry, saved: e.saved }) })

  async function askExecute() {
    if (await confirm({
      title: 'Run this query?', action: 'Run query',
      body: <><p className="mb-3">It runs on <strong className="text-text">{connection.name}</strong> in read-only mode with a time and row limit.</p><SqlView sql={entry.sql} className="max-h-64 overflow-auto rounded-lg bg-ink p-3 text-text" /></>,
    })) execute.mutate()
  }

  if (entry.status === 'clarification') {
    return <div className="card animate-rise border-warn/40 p-4">{entry.understanding && <p className="mb-2 text-dim">{entry.understanding}</p>}<p className="font-medium">{entry.clarification}</p><p className="mt-2 text-xs text-dim">Type your answer below to continue.</p></div>
  }
  if (!entry.sql) {
    return <div className="card animate-rise space-y-3 p-4"><Notice tone="bad">{entry.error || 'The model did not return SQL.'}</Notice><Button small icon={RefreshCw} disabled={busy} onClick={onRegenerate}>Try again</Button></div>
  }

  const report = entry.validation
  return (
    <article className="card animate-rise overflow-hidden">
      {entry.understanding && <div className="px-4 pt-4"><h3 className="text-xs text-dim">Understanding</h3><p className="mt-0.5">{entry.understanding}</p></div>}
      <div className="p-4">
        <div className="overflow-hidden rounded-lg border border-line">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line bg-raised/60 py-1 pr-1 pl-3">
            <span className="text-xs text-dim">{DB_LABELS[entry.db_type]} SQL{entry.edited && ', edited'}</span>
            {changed ? <Badge tone="warn">Not validated</Badge> : <StatusBadge status={entry.status} />}
            <span className="ml-auto flex">
              <IconButton icon={Copy} label="Copy SQL" onClick={() => navigator.clipboard.writeText(sql).then(() => toast('SQL copied'), () => toast('The browser blocked copying.', 'bad'))} />
              <IconButton icon={Pencil} label={editing ? 'Stop editing' : 'Edit SQL'} onClick={() => { if (editing) setSql(entry.sql); setEditing(!editing) }} />
              <IconButton icon={RefreshCw} label="Regenerate" disabled={busy} onClick={onRegenerate} />
              <IconButton icon={Download} label="Export .sql file" onClick={() => saveFile(sql, `query-${entry.id}.sql`)} />
              <IconButton icon={entry.saved ? BookmarkCheck : Bookmark} label={entry.saved ? 'Remove from saved' : 'Save query'} onClick={() => save.mutate(!entry.saved)} />
            </span>
          </div>
          {editing ? <SqlEditor label="Edit SQL" value={sql} onChange={setSql} /> : <SqlView sql={entry.sql} className="max-h-[28rem] overflow-auto bg-ink p-4" />}
        </div>
        {!changed && report && report.errors.length > 0 && <div className="mt-3"><Notice tone="bad"><ul className="space-y-1">{report.errors.map((e) => <li key={e}>{e}</li>)}</ul></Notice></div>}
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button small icon={ShieldCheck} busy={validate.isPending} disabled={!sql.trim()} onClick={() => validate.mutate()}>Validate</Button>
          <Button small variant="primary" icon={Play} busy={execute.isPending} disabled={entry.status !== 'valid' || changed} title={changed ? 'Validate your changes first' : undefined} onClick={askExecute}>Run query</Button>
          <span className="ml-auto text-xs text-dim">{entry.model_label}, {duration(entry.generation_ms)}{entry.attempts > 1 && ', corrected once'}</span>
        </div>
      </div>
      {(entry.explanation || (report && report.tables.length > 0)) && (
        <div className="grid gap-4 border-t border-line p-4 sm:grid-cols-[1.4fr_1fr]">
          <div>{entry.explanation && <><h3 className="mb-1 text-xs text-dim">{entry.edited ? 'Explanation of the original SQL' : 'Explanation'}</h3><p className="whitespace-pre-wrap">{entry.explanation}</p></>}</div>
          {report && report.tables.length > 0 && <div className="space-y-3">
            <div><h3 className="mb-1.5 text-xs text-dim">Tables used</h3><div className="flex flex-wrap gap-1.5">{report.tables.map((t) => <Badge key={t} tone="info"><span className="font-mono">{t}</span></Badge>)}</div></div>
            {report.columns.length > 0 && <div><h3 className="mb-1.5 text-xs text-dim">Columns used</h3><div className="flex flex-wrap gap-1.5">{report.columns.map((c) => <Badge key={c}><span className="font-mono">{c}</span></Badge>)}</div></div>}
          </div>}
        </div>
      )}
      {result && <div className="border-t border-line"><ResultTable result={result} /></div>}
    </article>
  )
}

function Conversation({ connection, connections, onConnection, models }: { connection: Connection; connections: Connection[]; onConnection: (id: number) => void; models: Model[] }) {
  const projectId = useProjectId()
  const [params, setParams] = useSearchParams()
  const key = `${projectId}-${connection.id}`
  const [entries, setEntries] = useState<HistoryEntry[]>(() => conversations.get(key) ?? [])
  const [question, setQuestion] = useState('')
  const [pending, setPending] = useState<string | null>(null)
  const [modelChoice, setModelChoice] = useState<number | null>(null)
  const [panel, setPanel] = useState(false)
  const [useMemory, setUseMemory] = useState(() => localStorage.getItem('qc-chat-memory') === '1')
  const end = useRef<HTMLDivElement>(null)
  const schema = useProjectData<Schema>(connection.schema_synced_at ? `/connections/${connection.id}/schema` : null)
  const prompts = useProjectData<Prompt[]>(`/prompts?connection_id=${connection.id}`)
  const linked = params.get('h')
  const opened = useProjectData<HistoryEntry>(linked ? `/history/${linked}` : null)

  const model = models.find((m) => m.id === modelChoice) ?? models.find((m) => m.is_active)
  const prompt = prompts.data?.find((p) => p.is_active)
  const latest = entries.at(-1)
  const memoryIds = entries.filter((e) => e.sql || e.clarification).slice(-MAX_HISTORY_TURNS).map((e) => e.id)
  const activeHistoryIds = useMemory
    ? memoryIds
    : latest?.status === 'clarification' ? [latest.id] : []

  useEffect(() => { conversations.set(key, entries) }, [key, entries])
  useEffect(() => { localStorage.setItem('qc-chat-memory', useMemory ? '1' : '0') }, [useMemory])
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [entries.length, pending])
  // Open an entry linked from history, switching database first when needed.
  useEffect(() => {
    const entry = opened.data
    if (!linked || !entry) return
    if (entry.connection_id && entry.connection_id !== connection.id && connections.some((c) => c.id === entry.connection_id)) {
      setParams({ c: String(entry.connection_id), h: linked }, { replace: true })
      return
    }
    setEntries((list) => (list.some((e) => e.id === entry.id) ? list : [...list, entry]))
    setParams({ c: String(connection.id) }, { replace: true })
  }, [opened.data, linked, connection.id, connections, setParams])

  const generate = useAction((base, input: { question: string; historyIds?: number[] }) => api.post<HistoryEntry>(`${base}/query/generate`, {
    connection_id: connection.id, question: input.question, model_id: model?.id ?? null, history_ids: input.historyIds ?? [],
  }), { onSuccess: (entry) => setEntries((list) => [...list, entry]) })

  function ask(text: string, historyIds?: number[]) {
    if (text.trim().length < 2 || generate.isPending) return
    setPending(text.trim())
    setQuestion('')
    generate.mutate({ question: text.trim(), historyIds }, {
      onError: () => setQuestion(text),
      onSettled: () => setPending(null),
    })
  }

  const blocker = !connection.schema_synced_at
    ? <>Import the schema of this database first. <Link className="underline" to={`/p/${projectId}/schema?c=${connection.id}`}>Open Schema explorer</Link></>
    : !model ? <>No model is active. <Link className="underline" to={`/p/${projectId}/models`}>Open Model manager</Link></> : null
  const selected = schema.data?.tables.filter((t) => t.selected) ?? []

  return (
    <div className="flex h-full min-h-0">
      <aside className={`w-72 shrink-0 flex-col gap-4 overflow-y-auto border-r border-line bg-panel/50 p-4 ${panel ? 'absolute inset-y-0 left-0 z-20 flex bg-panel lg:static' : 'hidden lg:flex'}`}>
        <Field label="Database"><select className="input" value={connection.id} onChange={(e) => onConnection(Number(e.target.value))}>{connections.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
        <Field label="Model"><select className="input" value={model?.id ?? ''} onChange={(e) => setModelChoice(Number(e.target.value))}>{!model && <option value="">None active</option>}{models.map((m) => <option key={m.id} value={m.id}>{m.name}{m.is_active ? ' (active)' : ''}</option>)}</select></Field>
        <Link to={`/p/${projectId}/prompts?c=${connection.id}`} className="flex items-center gap-3 rounded-lg border border-line bg-panel p-3 hover:border-violet/50">
          <ScrollText className="size-4 text-violet" /><span className="min-w-0"><span className="block truncate font-medium">{prompt?.name ?? 'Starter prompt'}</span><span className="text-xs text-dim">{prompt ? `Version ${prompt.current_version}` : 'Create your own in Prompt studio'}</span></span>
        </Link>
        <div>
          <p className="mb-1.5 font-medium">Schema</p>
          {selected.map((t) => (
            <details key={t.key} className="group">
              <summary className="flex list-none items-center gap-2 rounded-md px-1.5 py-1.5 hover:bg-raised">{t.kind === 'view' ? <Eye className="size-4 shrink-0 text-blue" /> : <Table2 className="size-4 shrink-0 text-violet" />}<span className="truncate font-mono text-xs" title={t.key}>{t.name}</span></summary>
              <ul className="mb-2 ml-3.5 border-l border-line pl-4">{t.columns.filter((c) => c.selected).map((c) => <li key={c.name}><button className="w-full truncate py-0.5 text-left font-mono text-xs text-dim hover:text-text" title={`Add ${c.name} to the question`} onClick={() => setQuestion((q) => `${q}${q && !q.endsWith(' ') ? ' ' : ''}${c.name} `)}>{c.name} <span className="opacity-60">{c.type}</span></button></li>)}</ul>
            </details>
          ))}
          {schema.data && selected.length === 0 && <p className="text-xs text-dim">No tables are selected.</p>}
        </div>
      </aside>

      <section className="flex min-w-0 flex-1 flex-col">
        <div className="flex h-12 shrink-0 items-center gap-2 border-b border-line px-4">
          <span className="lg:hidden"><IconButton icon={PanelLeft} label="Toggle settings" onClick={() => setPanel(!panel)} /></span>
          <h1 className="font-semibold">Query Studio</h1>
          <span className="ml-auto"><Button small variant="ghost" icon={Plus} disabled={!entries.length} onClick={() => setEntries([])}>New chat</Button></span>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl space-y-6 p-4 sm:p-6">
            {entries.length === 0 && !pending && (
              <div className="pt-[12vh] text-center">
                <div className="mx-auto mb-5 w-fit rounded-2xl bg-gradient-to-br from-violet/30 to-blue/20 p-4"><MessageSquareCode className="size-7 text-violet" /></div>
                <h2 className="text-xl font-semibold tracking-tight">What do you want to know about {connection.name}?</h2>
                <p className="mx-auto mt-2 max-w-md text-dim">Write in English or ગુજરાતી. You get SQL to review first; nothing runs until you confirm.</p>
              </div>
            )}
            {entries.map((entry) => (
              <div key={entry.id} className="space-y-3">
                <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-violet/20 px-4 py-2.5 whitespace-pre-wrap">{entry.question}</p>
                <Answer entry={entry} connection={connection} busy={generate.isPending} onRegenerate={() => ask(entry.question)} onChange={(next) => setEntries((list) => list.map((e) => (e.id === next.id ? next : e)))} />
              </div>
            ))}
            {pending && <div className="space-y-3" role="status">
              <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-violet/20 px-4 py-2.5 whitespace-pre-wrap">{pending}</p>
              <div className="card space-y-3 p-4"><p className="text-dim">Writing and checking SQL with {model?.name}…</p><div className="h-3 w-2/3 animate-pulse rounded bg-raised" /><div className="h-3 w-1/2 animate-pulse rounded bg-raised" /></div>
            </div>}
            <div ref={end} />
          </div>
        </div>
        <div className="shrink-0 px-4 pb-4 sm:px-6">
          <div className="mx-auto max-w-3xl">
            {blocker && <div className="mb-2"><Notice>{blocker}</Notice></div>}
            <form className="flex items-end gap-2 rounded-2xl border border-line bg-panel p-2 transition-colors focus-within:border-violet" onSubmit={(e) => { e.preventDefault(); ask(question, activeHistoryIds) }}>
              <textarea aria-label="Question" rows={2} maxLength={4000} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder={latest?.status === 'clarification' ? 'Your answer' : 'Ask a question'} className="max-h-48 min-h-11 flex-1 resize-none bg-transparent px-2.5 py-2 outline-none [field-sizing:content] placeholder:text-dim/70"
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit() } }} />
              <Button type="submit" variant="primary" icon={ArrowUp} busy={generate.isPending} disabled={!!blocker || question.trim().length < 2}>Generate SQL</Button>
            </form>
            {model?.provider !== 'custom_pytorch' && (
              <div className="mt-2 px-1">
                <Check checked={useMemory} onChange={setUseMemory}
                  label={<span className="text-xs text-dim">Use chat memory (last {MAX_HISTORY_TURNS} turns) — turn on only for follow-up questions</span>} />
              </div>
            )}
          </div>
        </div>
      </section>

      <aside className="hidden w-64 shrink-0 space-y-6 overflow-y-auto border-l border-line bg-panel/50 p-4 xl:block">
        <section>
          <h2 className="mb-2 font-medium">Validation</h2>
          {latest?.validation
            ? <ul className="space-y-2">{CHECKS.map(([k, label]) => { const ok = latest.validation!.checks[k]; return <li key={k} className="flex items-center gap-2">{ok ? <CircleCheck className="size-4 text-good" /> : <CircleX className="size-4 text-bad" />}{label}<span className="sr-only">{ok ? 'passed' : 'failed'}</span></li> })}</ul>
            : <p className="flex items-center gap-2 text-dim"><CircleDashed className="size-4" />Waiting for SQL</p>}
          <p className="mt-3 text-xs text-dim">Valid means the SQL is safe and fits the schema. Read it to confirm that it answers your question.</p>
        </section>
        <section className="space-y-1.5">
          <h2 className="font-medium">Model</h2>
          {model ? <>
            <p>{model.name}</p><p className="text-xs text-dim">{PROVIDER_LABELS[model.provider]}</p><p className="font-mono text-xs break-all text-dim">{model.model_name}</p>
            <p className="text-xs text-dim">Temperature {model.temperature}, {model.context_length.toLocaleString()} token context</p><StatusBadge status={model.health} />
            {model.provider === 'custom_pytorch'
              ? <p className="text-xs text-warn">This model does not use your prompt or schema settings.</p>
              : <p className="text-xs text-dim">
                  {useMemory
                    ? `Chat memory: ON (${memoryIds.length}/${MAX_HISTORY_TURNS} turns)`
                    : 'Chat memory: OFF (standalone)'}
                </p>}
          </> : <p className="text-dim">None active</p>}
        </section>
        <section className="space-y-1.5">
          <h2 className="font-medium">Database</h2>
          <p>{connection.name}</p><p className="text-xs text-dim">{DB_LABELS[connection.db_type]}, {selected.length} of {schema.data?.tables.length ?? 0} tables available to AI</p><StatusBadge status={connection.status} />
        </section>
      </aside>
    </div>
  )
}

export function StudioPage() {
  const { query, connection, select } = useConnection()
  const models = useProjectData<Model[]>('/models')
  if (!query.data || !models.data) return <div className="p-6"><Loaded query={query.data ? models : query}>{() => null}</Loaded></div>
  if (!connection) return <div className="mx-auto max-w-2xl p-8"><div className="card"><NeedConnection /></div></div>
  return <div className="relative h-full"><Conversation key={connection.id} connection={connection} connections={query.data} onConnection={select} models={models.data} /></div>
}
