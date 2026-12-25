import { Check as CheckIcon, Download, Minus, Play, Square, TestTubeDiagonal, Trash2, X } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { SqlView } from '@/components/Sql'
import { Button, Check, Empty, Field, IconButton, Loaded, Modal, Notice, Page, Progress, StatusBadge } from '@/components/ui'
import { useFeedback } from '@/contexts/FeedbackContext'
import { useAction, useProjectData } from '@/hooks/useApi'
import { api, saveFile } from '@/services/api'
import { dateTime, duration, isActive, percent } from '@/services/format'
import type { Connection, Dataset, Evaluation, EvaluationDetail, EvaluationSummary, Model } from '@/types'

const METRICS: { key: keyof EvaluationSummary; label: string; lowerIsBetter?: boolean; ms?: boolean }[] = [
  { key: 'exact_match', label: 'Exact match' }, { key: 'execution_accuracy', label: 'Execution accuracy' },
  { key: 'syntax_validity', label: 'Valid syntax' }, { key: 'schema_validity', label: 'Valid schema' },
  { key: 'unknown_table_rate', label: 'Unknown tables', lowerIsBetter: true }, { key: 'unknown_column_rate', label: 'Unknown columns', lowerIsBetter: true },
  { key: 'avg_ms', label: 'Average time', lowerIsBetter: true, ms: true },
]

function StartForm({ datasets, connections, models, onClose, onStarted }: { datasets: Dataset[]; connections: Connection[]; models: Model[]; onClose: () => void; onStarted: (id: number) => void }) {
  const [form, setForm] = useState({ name: '', dataset_id: datasets[0].id, connection_id: connections[0].id, model_ids: [] as number[], split: 'test', limit: 50, with_execution: false })
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change })
  const start = useAction((base, body: typeof form) => api.post<Evaluation>(`${base}/evaluations`, body), { success: 'Evaluation started', onSuccess: (r) => { onClose(); onStarted(r.id) } })
  return (
    <Modal title="Compare models" onClose={onClose} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" icon={Play} type="submit" form="evaluation-form" disabled={!form.model_ids.length} busy={start.isPending}>Start evaluation</Button></>}>
      <form id="evaluation-form" className="grid gap-4 sm:grid-cols-2" onSubmit={(e: FormEvent) => { e.preventDefault(); start.mutate(form) }}>
        <Field label="Name" className="sm:col-span-2"><input className="input" required maxLength={120} value={form.name} onChange={(e) => set({ name: e.target.value })} placeholder="Gemini compared with local model" /></Field>
        <Field label="Dataset"><select className="input" value={form.dataset_id} onChange={(e) => set({ dataset_id: Number(e.target.value) })}>{datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
        <Field label="Database"><select className="input" value={form.connection_id} onChange={(e) => set({ connection_id: Number(e.target.value) })}>{connections.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
        <Field label="Questions from"><select className="input" value={form.split} onChange={(e) => set({ split: e.target.value })}><option value="test">Test split</option><option value="validation">Validation split</option><option value="train">Train split</option><option value="all">All examples</option></select></Field>
        <Field label="Maximum questions" hint="Each question is sent to every model."><input className="input" type="number" min={1} max={1000} value={form.limit} onChange={(e) => set({ limit: Number(e.target.value) })} /></Field>
        <fieldset className="space-y-2.5 rounded-lg border border-line p-4 sm:col-span-2"><legend className="px-1 font-medium">Models</legend>{models.map((m) => <Check key={m.id} label={m.name} checked={form.model_ids.includes(m.id)} onChange={(on) => set({ model_ids: on ? [...form.model_ids, m.id] : form.model_ids.filter((i) => i !== m.id) })} />)}</fieldset>
        <div className="sm:col-span-2"><Check label="Run the queries to compare results" hint="Runs the expected and generated SELECT queries on the database, read-only and with limits. Needed for execution accuracy." checked={form.with_execution} onChange={(with_execution) => set({ with_execution })} /></div>
      </form>
    </Modal>
  )
}

const Mark = ({ value }: { value: boolean | null }) => value === null
  ? <Minus className="size-4 text-dim" aria-label="Not measured" />
  : value ? <CheckIcon className="size-4 text-good" aria-label="Yes" /> : <X className="size-4 text-bad" aria-label="No" />

function Report({ id }: { id: number }) {
  const { confirm } = useFeedback()
  const report = useProjectData<EvaluationDetail>(`/evaluations/${id}`, (d) => (d && isActive(d.status) ? 1500 : false))
  const [failuresOnly, setFailuresOnly] = useState(false)
  const stop = useAction((base, _: void) => api.post(`${base}/evaluations/${id}/cancel`), { success: 'Stopping after the current question' })
  const remove = useAction((base, _: void) => api.delete(`${base}/evaluations/${id}`), { success: 'Evaluation deleted' })
  return (
    <Loaded query={report} height="h-80" rows={1}>
      {(r) => {
        const best = (key: keyof EvaluationSummary, lower?: boolean) => {
          const values = r.summary.map((s) => s[key]).filter((v): v is number => typeof v === 'number')
          return r.summary.length > 1 && new Set(values).size > 1 ? (lower ? Math.min(...values) : Math.max(...values)) : null
        }
        const rows = failuresOnly ? r.results.filter((x) => !(x.execution ?? x.exact)) : r.results
        return (
          <div className="card min-w-0">
            <div className="flex flex-wrap items-center gap-3 border-b border-line p-5">
              <div className="mr-auto"><h2 className="text-lg font-semibold">{r.name}</h2><p className="text-xs text-dim">{r.split} split, {dateTime(r.created_at)}</p></div>
              <StatusBadge status={r.status} />
              {isActive(r.status) ? <Button small variant="danger" icon={Square} onClick={() => stop.mutate()}>Stop</Button> : <>
                <IconButton icon={Download} label="Export report" onClick={() => saveFile(JSON.stringify(r, null, 2), `${r.name}.json`)} />
                <IconButton icon={Trash2} danger label="Delete evaluation" onClick={async () => { if (await confirm({ title: `Delete ${r.name}?`, action: 'Delete', danger: true, body: 'The report is deleted. Models and datasets are kept.' })) remove.mutate() }} />
              </>}
            </div>
            <div className="space-y-6 p-5">
              {isActive(r.status) && <div><Progress label="Evaluation progress" value={r.total ? r.done / r.total : 0} /><p className="mt-2 text-xs text-dim">{r.done} of {r.total} answers</p></div>}
              {r.error && <Notice tone="bad">{r.error}</Notice>}
              {r.summary.length > 0 && <div className="overflow-x-auto rounded-lg border border-line"><table className="table-base">
                <thead><tr><th>Metric</th>{r.summary.map((s) => <th key={s.model_id} className="text-text!">{s.model}<span className="block font-normal text-dim">{s.examples} questions</span></th>)}</tr></thead>
                <tbody>{METRICS.map((m) => { const top = best(m.key, m.lowerIsBetter); return <tr key={m.key}><td className="text-dim">{m.label}</td>{r.summary.map((s) => { const v = s[m.key] as number | null; return <td key={s.model_id} className={`tabular-nums ${top !== null && v === top ? 'font-semibold text-good' : ''}`}>{m.ms ? duration(v ?? 0) : percent(v)}</td> })}</tr> })}</tbody>
              </table></div>}
              {r.results.length > 0 && <section>
                <div className="mb-3 flex flex-wrap items-center justify-between gap-3"><h3 className="font-medium">Answers</h3><Check label="Only wrong answers" checked={failuresOnly} onChange={setFailuresOnly} /></div>
                <ul className="divide-y divide-line/60 rounded-lg border border-line">{rows.map((x, i) => (
                  <li key={i}><details>
                    <summary className="flex list-none items-center gap-4 px-4 py-2.5 hover:bg-raised/40"><span className="min-w-0 flex-1 truncate">{x.question}</span><span className="hidden max-w-40 truncate text-xs text-dim sm:block">{x.model}</span><span className="flex items-center gap-1 text-xs text-dim">Exact <Mark value={x.exact} /></span><span className="flex items-center gap-1 text-xs text-dim">Result <Mark value={x.execution} /></span></summary>
                    <div className="grid gap-3 px-4 pb-4 md:grid-cols-2"><div><p className="mb-1 text-xs text-dim">Expected</p><SqlView sql={x.expected} className="rounded-lg bg-ink p-3" /></div><div><p className="mb-1 text-xs text-dim">Generated in {duration(x.ms)}</p><SqlView sql={x.generated || 'No SQL'} className="rounded-lg bg-ink p-3" /></div>{x.note && <p className="text-xs text-warn md:col-span-2">{x.note}</p>}</div>
                  </details></li>
                ))}</ul>
              </section>}
            </div>
          </div>
        )
      }}
    </Loaded>
  )
}

export function EvaluationPage() {
  const runs = useProjectData<Evaluation[]>('/evaluations', (d) => (d?.some((r) => isActive(r.status)) ? 2500 : false))
  const datasets = useProjectData<Dataset[]>('/datasets')
  const connections = useProjectData<Connection[]>('/connections')
  const models = useProjectData<Model[]>('/models')
  const [openId, setOpenId] = useState<number | null>(null)
  const [starting, setStarting] = useState(false)
  const ready = connections.data?.filter((c) => c.schema_synced_at) ?? []
  const missing = [!datasets.data?.length && 'a dataset', !ready.length && 'a connected database', !models.data?.length && 'a model'].filter(Boolean)
  const current = runs.data?.find((r) => r.id === openId) ?? runs.data?.[0]
  const add = <Button variant="primary" icon={Play} disabled={missing.length > 0} onClick={() => setStarting(true)}>Compare models</Button>
  return (
    <Page title="Evaluation" description="Ask several models the same questions and compare their SQL with the expected answers." actions={add}>
      <Loaded query={runs} height="h-40">
        {(list) => !current
          ? <div className="card"><Empty icon={TestTubeDiagonal} title="No evaluations yet" action={add}>{missing.length ? `First add ${missing.join(', ')}.` : 'Use a test split that the models have not seen.'}</Empty></div>
          : <div className="grid items-start gap-5 lg:grid-cols-[240px_1fr]">
              <ul className="card p-2">{list.map((r) => <li key={r.id}><button onClick={() => setOpenId(r.id)} className={`flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left ${r.id === current.id ? 'bg-violet/15' : 'hover:bg-raised'}`}><span className="min-w-0 flex-1 truncate">{r.name}</span><StatusBadge status={r.status} /></button></li>)}</ul>
              <Report key={current.id} id={current.id} />
            </div>}
      </Loaded>
      {starting && <StartForm datasets={datasets.data!} connections={ready} models={models.data!} onClose={() => setStarting(false)} onStarted={setOpenId} />}
    </Page>
  )
}
