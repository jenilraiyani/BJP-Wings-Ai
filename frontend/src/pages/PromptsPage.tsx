import { Download, Eye, FlaskConical, History, Plus, RotateCcw, Save, ScrollText, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useBlocker } from 'react-router-dom'
import { ConnectionSelect, NeedConnection, useConnection } from '@/components/ConnectionPicker'
import { FileButton } from '@/components/FileButton'
import { SqlEditor, SqlView } from '@/components/Sql'
import { Badge, Button, Empty, Field, IconButton, Loaded, Modal, Notice, Page, StatusBadge } from '@/components/ui'
import { useFeedback } from '@/contexts/FeedbackContext'
import { useAction, useProjectData } from '@/hooks/useApi'
import { api } from '@/services/api'
import { dateTime, duration, readJsonFile } from '@/services/format'
import type { Connection, Generation, Model, Prompt, PromptContent, PromptDetail, PromptVersion, Schema } from '@/types'

const TEXT_FIELDS: { key: keyof PromptContent; label: string; hint: string; rows: number }[] = [
  { key: 'system_prompt', label: 'System prompt', hint: 'The role and main instruction for the AI.', rows: 5 },
  { key: 'database_instructions', label: 'Database instructions', hint: 'What this database is for and how it is organised.', rows: 4 },
  { key: 'sql_rules', label: 'SQL generation rules', hint: 'Style and correctness rules for every query.', rows: 6 },
  { key: 'relationship_instructions', label: 'Relationship instructions', hint: 'Joins that are not defined as foreign keys.', rows: 4 },
  { key: 'business_rules', label: 'Business rules', hint: "Meanings the AI can't guess, such as what counts as an active voter.", rows: 5 },
  { key: 'language_instructions', label: 'Language instructions', hint: 'How to handle English and Gujarati, names and spellings.', rows: 4 },
]
const TABS = ['Instructions', 'Descriptions', 'Examples', 'Test', 'Versions'] as const

function Descriptions({ connection, content, onChange }: { connection: Connection; content: PromptContent; onChange: (c: PromptContent) => void }) {
  const schema = useProjectData<Schema>(connection.schema_synced_at ? `/connections/${connection.id}/schema` : null)
  const [open, setOpen] = useState('')
  if (!connection.schema_synced_at) return <Notice>Import the schema first to describe its tables here.</Notice>
  const set = (field: 'table_descriptions' | 'column_descriptions', key: string, text: string) => {
    const next = { ...content[field], [key]: text }
    if (!text) delete next[key]
    onChange({ ...content, [field]: next })
  }
  return (
    <Loaded query={schema}>
      {({ tables }) => <>
        <p className="mb-4 text-dim">These are saved with this prompt version. An empty field uses the description from Schema explorer.</p>
        <ul className="space-y-2">
          {tables.map((t) => (
            <li key={t.key} className="rounded-lg border border-line p-3">
              <div className="grid items-center gap-3 md:grid-cols-[240px_1fr_auto]">
                <span className="truncate font-mono text-[13px]" title={t.key}>{t.key}</span>
                <input className="input" aria-label={`Description of ${t.key}`} placeholder={t.description || 'No description'} value={content.table_descriptions[t.key] ?? ''} onChange={(e) => set('table_descriptions', t.key, e.target.value)} />
                <Button small variant="ghost" aria-expanded={open === t.key} onClick={() => setOpen(open === t.key ? '' : t.key)}>{open === t.key ? 'Hide columns' : 'Columns'}</Button>
              </div>
              {open === t.key && <div className="mt-3 space-y-2 border-t border-line pt-3">
                {t.columns.map((c) => <div key={c.name} className="grid items-center gap-3 md:grid-cols-[240px_1fr]">
                  <span className="truncate pl-3 font-mono text-xs text-dim">{c.name}</span>
                  <input className="input" aria-label={`Description of ${t.key}.${c.name}`} placeholder={c.description || 'No description'} value={content.column_descriptions[`${t.key}.${c.name}`] ?? ''} onChange={(e) => set('column_descriptions', `${t.key}.${c.name}`, e.target.value)} />
                </div>)}
              </div>}
            </li>
          ))}
        </ul>
      </>}
    </Loaded>
  )
}

function Examples({ content, onChange }: { content: PromptContent; onChange: (c: PromptContent) => void }) {
  const update = (index: number, change: object) => onChange({ ...content, examples: content.examples.map((e, i) => (i === index ? { ...e, ...change } : e)) })
  return (
    <div className="space-y-4">
      <p className="text-dim">Pairs of question and correct SQL. The five closest to each new question are sent to the model.</p>
      {content.examples.map((example, i) => (
        <div key={i} className="space-y-3 rounded-lg border border-line p-4">
          <div className="flex items-start gap-2">
            <Field label={`Question ${i + 1}`} className="flex-1"><input className="input" value={example.question} onChange={(e) => update(i, { question: e.target.value })} placeholder="Find voters whose father's name is the same but surname is different" /></Field>
            <IconButton icon={Trash2} danger label={`Remove example ${i + 1}`} onClick={() => onChange({ ...content, examples: content.examples.filter((_, n) => n !== i) })} />
          </div>
          <Field label="Expected SQL"><SqlEditor value={example.sql} onChange={(sql) => update(i, { sql })} /></Field>
        </div>
      ))}
      <Button icon={Plus} onClick={() => onChange({ ...content, examples: [...content.examples, { question: '', sql: '' }] })}>Add example</Button>
    </div>
  )
}

function TestPanel({ connection, content }: { connection: Connection; content: PromptContent }) {
  const models = useProjectData<Model[]>('/models')
  const [question, setQuestion] = useState('')
  const [modelId, setModelId] = useState('')
  const [result, setResult] = useState<(Generation & { model: string }) | null>(null)
  const [preview, setPreview] = useState<{ messages: { role: string; content: string }[]; context: { estimated_tokens: number; tables_omitted: number } } | null>(null)
  const body = { connection_id: connection.id, content, question, model_id: modelId ? Number(modelId) : null }
  const run = useAction((base, _: void) => api.post<Generation & { model: string }>(`${base}/prompts/test`, body), { onSuccess: setResult })
  const show = useAction((base, _: void) => api.post<NonNullable<typeof preview>>(`${base}/prompts/test`, { ...body, preview_only: true }), { onSuccess: setPreview })
  const ready = question.trim().length > 1 && connection.schema_synced_at !== null
  return (
    <div className="space-y-4">
      <p className="text-dim">Tests what is on screen, including changes you have not saved. Nothing is run on the database or added to history.</p>
      {!connection.schema_synced_at && <Notice>Import the schema for this database before testing.</Notice>}
      <Field label="Test question"><textarea className="input" rows={2} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="પટેલ અટકવાળા કેટલા મતદારો છે?" /></Field>
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Model" className="w-60"><select className="input" value={modelId} onChange={(e) => setModelId(e.target.value)}><option value="">Active model</option>{models.data?.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></Field>
        <Button variant="primary" icon={FlaskConical} disabled={!ready} busy={run.isPending} onClick={() => run.mutate()}>Run test</Button>
        <Button icon={Eye} disabled={!ready} busy={show.isPending} onClick={() => show.mutate()}>Preview full prompt</Button>
      </div>
      {result && <div className="space-y-3 rounded-lg border border-line p-4" aria-live="polite">
        <div className="flex flex-wrap items-center gap-3"><StatusBadge status={result.status} /><span className="text-xs text-dim">{result.model}, {duration(result.generation_ms)}</span></div>
        {(result.error || result.clarification) && <p>{result.error || result.clarification}</p>}
        {result.sql && <SqlView sql={result.sql} className="rounded-lg bg-ink p-3" />}
        {result.validation?.errors.map((e) => <Notice key={e} tone="bad">{e}</Notice>)}
        {result.explanation && <p className="text-dim">{result.explanation}</p>}
      </div>}
      {preview && <Modal wide title="Full prompt" onClose={() => setPreview(null)}>
        <p className="mb-3 text-dim">About {preview.context.estimated_tokens.toLocaleString()} tokens{preview.context.tables_omitted > 0 && `, ${preview.context.tables_omitted} tables left out to save space`}.</p>
        {preview.messages.map((m, i) => <div key={i} className="mb-4"><p className="mb-1 font-medium capitalize">{m.role}</p><pre className="rounded-lg bg-ink p-4 font-mono text-xs leading-5 whitespace-pre-wrap">{m.content}</pre></div>)}
      </Modal>}
    </div>
  )
}

function Versions({ prompt, onRestored }: { prompt: PromptDetail; onRestored: (p: PromptDetail) => void }) {
  const versions = useProjectData<PromptVersion[]>(`/prompts/${prompt.id}/versions`)
  const { confirm } = useFeedback()
  const [viewing, setViewing] = useState<PromptVersion | null>(null)
  const restore = useAction((base, v: number) => api.post<PromptDetail>(`${base}/prompts/${prompt.id}/versions/${v}/restore`), { success: 'Restored as a new version', onSuccess: onRestored })
  return (
    <Loaded query={versions}>
      {(list) => <>
        <ul className="divide-y divide-line/60">
          {list.map((v) => (
            <li key={v.version} className="flex flex-wrap items-center gap-3 py-3">
              <span className="font-medium">Version {v.version}</span>
              {v.version === prompt.current_version && <Badge tone="info">Current</Badge>}
              <span className="min-w-0 flex-1 truncate text-dim">{v.note || 'No note'}</span>
              <span className="text-xs text-dim">{dateTime(v.created_at)}</span>
              <Button small icon={Eye} onClick={() => setViewing(v)}>View</Button>
              <Button small icon={RotateCcw} disabled={v.version === prompt.current_version} busy={restore.isPending && restore.variables === v.version} onClick={async () => {
                if (await confirm({ title: `Restore version ${v.version}?`, action: 'Restore', body: 'It becomes the newest version. Existing versions stay in the list, but unsaved changes on screen are lost.' })) restore.mutate(v.version)
              }}>Restore</Button>
            </li>
          ))}
        </ul>
        {viewing && <Modal wide title={`Version ${viewing.version}`} onClose={() => setViewing(null)}>
          {TEXT_FIELDS.map((f) => viewing.content[f.key] ? <div key={f.key} className="mb-4"><h3 className="mb-1 font-medium">{f.label}</h3><pre className="rounded-lg bg-ink p-3 font-mono text-xs leading-5 whitespace-pre-wrap">{viewing.content[f.key] as string}</pre></div> : null)}
          <h3 className="mb-2 font-medium">{viewing.content.examples.length} examples</h3>
          {viewing.content.examples.map((e, i) => <div key={i} className="mb-3 rounded-lg bg-ink p-3"><p className="mb-2">{e.question}</p><SqlView sql={e.sql} /></div>)}
        </Modal>}
      </>}
    </Loaded>
  )
}

function Editor({ prompt, connection, onDeleted }: { prompt: PromptDetail; connection: Connection; onDeleted: () => void }) {
  const { confirm, toast } = useFeedback()
  // The draft is only replaced after a save or restore, never by a background refresh.
  const [saved, setSaved] = useState(prompt)
  const [name, setName] = useState(prompt.name)
  const [content, setContent] = useState(prompt.content)
  const [note, setNote] = useState('')
  const [tab, setTab] = useState<(typeof TABS)[number]>('Instructions')
  const dirty = name !== saved.name || JSON.stringify(content) !== JSON.stringify(saved.content)
  const accept = (p: PromptDetail) => { setSaved(p); setName(p.name); setContent(p.content); setNote('') }

  const save = useAction((base, _: void) => api.put<PromptDetail>(`${base}/prompts/${prompt.id}`, { name, content, note }), { success: (p) => `Saved as version ${p.current_version}`, onSuccess: accept })
  const activate = useAction((base, _: void) => api.post(`${base}/prompts/${prompt.id}/activate`), { success: 'Query Studio now uses this prompt' })
  const remove = useAction((base, _: void) => api.delete(`${base}/prompts/${prompt.id}`), { success: 'Prompt deleted', onSuccess: onDeleted })
  const exportFile = useAction((base, _: void) => api.download(`${base}/prompts/${prompt.id}/export`, `${saved.name}.json`))

  const blocker = useBlocker(dirty)
  useEffect(() => {
    if (blocker.state !== 'blocked') return
    confirm({ title: 'Leave without saving?', action: 'Discard changes', danger: true, body: 'Your changes to this prompt are not saved.' })
      .then((ok) => (ok ? blocker.proceed() : blocker.reset()))
  }, [blocker, confirm])
  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  function submit() {
    if (!name.trim() || !content.system_prompt.trim()) return toast('A name and a system prompt are required.', 'bad')
    if (content.examples.some((e) => e.question.trim().length < 2 || !e.sql.trim())) return toast('Every example needs both a question and SQL.', 'bad')
    save.mutate()
  }

  return (
    <div className="card min-w-0" data-dirty={dirty}>
      <div className="flex flex-wrap items-center gap-2 border-b border-line p-4">
        <input aria-label="Prompt name" className="input min-w-40 flex-1 font-semibold sm:max-w-xs" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        <Badge>Version {saved.current_version}</Badge>
        {dirty && <Badge tone="warn">Unsaved</Badge>}
        <span className="ml-auto flex items-center gap-1">
          {prompt.is_active ? <Badge tone="info">Active</Badge> : <Button small busy={activate.isPending} onClick={() => activate.mutate()}>Make active</Button>}
          <IconButton icon={Download} label="Export prompt" onClick={() => exportFile.mutate()} />
          <IconButton icon={Trash2} danger label="Delete prompt" onClick={async () => { if (await confirm({ title: `Delete ${saved.name}?`, action: 'Delete prompt', danger: true, body: 'All of its versions are deleted.' })) remove.mutate() }} />
        </span>
      </div>
      <div role="tablist" className="flex gap-1 overflow-x-auto border-b border-line px-3">
        {TABS.map((t) => <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)} className={`-mb-px border-b-2 px-3 py-2.5 whitespace-nowrap ${tab === t ? 'border-violet font-medium' : 'border-transparent text-dim hover:text-text'}`}>{t}{t === 'Examples' && content.examples.length > 0 && ` (${content.examples.length})`}</button>)}
      </div>
      <div className="p-5">
        {tab === 'Instructions' && <div className="space-y-5">{TEXT_FIELDS.map((f) => (
          <Field key={f.key} label={f.label} hint={f.hint}><textarea className="input font-mono text-[13px] leading-6" rows={f.rows} maxLength={20000} value={content[f.key] as string} onChange={(e) => setContent({ ...content, [f.key]: e.target.value })} /></Field>
        ))}</div>}
        {tab === 'Descriptions' && <Descriptions connection={connection} content={content} onChange={setContent} />}
        {tab === 'Examples' && <Examples content={content} onChange={setContent} />}
        {tab === 'Test' && <TestPanel connection={connection} content={content} />}
        {tab === 'Versions' && <Versions prompt={saved} onRestored={accept} />}
      </div>
      {dirty && <div className="sticky bottom-0 flex flex-wrap items-center gap-2 rounded-b-xl border-t border-line bg-raised p-3">
        <input className="input min-w-40 flex-1" aria-label="Version note" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} placeholder="What changed? (optional)" />
        <Button onClick={() => accept(saved)}>Discard</Button>
        <Button variant="primary" icon={Save} busy={save.isPending} onClick={submit}>Save new version</Button>
      </div>}
    </div>
  )
}

export function PromptsPage() {
  const { query, connection, select } = useConnection()
  const prompts = useProjectData<Prompt[]>(connection ? `/prompts?connection_id=${connection.id}` : null)
  const [openId, setOpenId] = useState<number | null>(null)
  const current = prompts.data?.find((p) => p.id === openId) ?? prompts.data?.find((p) => p.is_active) ?? prompts.data?.[0]
  const detail = useProjectData<PromptDetail>(current ? `/prompts/${current.id}` : null)
  const { confirm } = useFeedback()
  const create = useAction(async (base, c: Connection) => {
    const content = await api.get<PromptContent>(`${base}/prompts/starter`)
    return api.post<PromptDetail>(`${base}/prompts`, { connection_id: c.id, name: `${c.name} prompt ${(prompts.data?.length ?? 0) + 1}`, content })
  }, { success: 'Prompt created from the starter text', onSuccess: (p) => setOpenId(p.id) })
  const importFile = useAction(async (base, input: { id: number; file: File }) => api.post<PromptDetail>(`${base}/prompts/import?connection_id=${input.id}`, await readJsonFile(input.file)), { success: 'Prompt imported as a new prompt', onSuccess: (p) => setOpenId(p.id) })
  const add = connection && <Button variant="primary" icon={Plus} busy={create.isPending} onClick={() => create.mutate(connection)}>New prompt</Button>

  async function open(id: number) {
    if (id === current?.id) return
    const dirty = document.querySelector('[data-dirty="true"]')
    if (!dirty || await confirm({ title: 'Switch prompt?', action: 'Discard changes', danger: true, body: 'Your unsaved changes will be lost.' })) setOpenId(id)
  }

  return (
    <Page title="Prompt studio" description="Teach the AI how this database works. Every save creates a version you can go back to."
      actions={connection && <><ConnectionSelect connections={query.data!} value={connection.id} onChange={select} /><FileButton label="Import" accept=".json" busy={importFile.isPending} onFile={(file) => importFile.mutate({ id: connection.id, file })} />{add}</>}>
      <Loaded query={query}>
        {() => !connection ? <div className="card"><NeedConnection /></div> : (
          <Loaded query={prompts} height="h-40">
            {(list) => list.length === 0
              ? <div className="card"><Empty icon={ScrollText} title={`No prompt for ${connection.name} yet`} action={add}>Query Studio uses built-in starter text until you create one.</Empty></div>
              : (
                <div className="grid items-start gap-5 lg:grid-cols-[220px_1fr]">
                  <ul className="card p-2">
                    {list.map((p) => <li key={p.id}><button onClick={() => open(p.id)} className={`flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left ${p.id === current?.id ? 'bg-violet/15' : 'hover:bg-raised'}`}><span className="min-w-0 flex-1 truncate">{p.name}</span>{p.is_active && <span className="size-2 rounded-full bg-violet" title="Active" />}<span className="flex items-center gap-1 text-xs text-dim"><History className="size-3" />{p.current_version}</span></button></li>)}
                  </ul>
                  <Loaded query={detail} height="h-96" rows={1}>
                    {(p) => <Editor key={p.id} prompt={p} connection={connection} onDeleted={() => setOpenId(null)} />}
                  </Loaded>
                </div>
              )}
          </Loaded>
        )}
      </Loaded>
    </Page>
  )
}
