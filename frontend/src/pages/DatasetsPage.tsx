import { CopyMinus, Download, FlaskConical, Pencil, Plus, ShieldCheck, Split as SplitIcon, Trash2 } from 'lucide-react'
import { useDeferredValue, useState, type FormEvent } from 'react'
import { FileButton } from '@/components/FileButton'
import { Pager } from '@/components/Pager'
import { SqlEditor, SqlView } from '@/components/Sql'
import { Badge, Button, Check, Empty, Field, IconButton, Loaded, Modal, Page } from '@/components/ui'
import { useFeedback } from '@/contexts/FeedbackContext'
import { useAction, useProjectData } from '@/hooks/useApi'
import { api, query } from '@/services/api'
import { DB_LABELS } from '@/services/format'
import type { Connection, Dataset, DatasetExample, DbType, Split } from '@/types'

const SIZE = 50
const SPLITS: Split[] = ['train', 'validation', 'test', 'unassigned']
const SPLIT_TONE: Record<Split, string> = { train: 'info', validation: 'warn', test: 'good', unassigned: 'dim' }

function ExampleForm({ dataset, example, onClose }: { dataset: Dataset; example: Partial<DatasetExample>; onClose: () => void }) {
  const [form, setForm] = useState({ question: example.question ?? '', sql: example.sql ?? '', split: example.split ?? 'unassigned' as Split })
  const save = useAction((base, body: typeof form) => {
    const url = `${base}/datasets/${dataset.id}/examples`
    return example.id ? api.put(`${url}/${example.id}`, body) : api.post(url, body)
  }, { success: 'Example saved', onSuccess: onClose })
  return (
    <Modal title={example.id ? 'Edit example' : 'Add example'} onClose={onClose} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" type="submit" form="example-form" busy={save.isPending}>Save example</Button></>}>
      <form id="example-form" className="space-y-4" onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(form) }}>
        <Field label="Question"><textarea className="input" required minLength={2} rows={2} value={form.question} onChange={(e) => setForm({ ...form, question: e.target.value })} /></Field>
        <Field label={`${DB_LABELS[dataset.db_type]} SQL`}><SqlEditor value={form.sql} onChange={(sql) => setForm({ ...form, sql })} /></Field>
        <Field label="Split"><select className="input" value={form.split} onChange={(e) => setForm({ ...form, split: e.target.value as Split })}>{SPLITS.map((s) => <option key={s}>{s}</option>)}</select></Field>
      </form>
    </Modal>
  )
}

function DatasetView({ dataset, onDeleted }: { dataset: Dataset; onDeleted: () => void }) {
  const { confirm } = useFeedback()
  const [search, setSearch] = useState('')
  const [onlyIssues, setOnlyIssues] = useState(false)
  const [offset, setOffset] = useState(0)
  const [example, setExample] = useState<Partial<DatasetExample> | null>(null)
  const [splitForm, setSplitForm] = useState<{ train: number; validation: number } | null>(null)
  const [checkAgainst, setCheckAgainst] = useState('')
  const base = `/datasets/${dataset.id}`
  const url = useDeferredValue(`${base}/examples${query({ search, only_issues: onlyIssues || null, limit: SIZE, offset })}`)
  const examples = useProjectData<{ items: DatasetExample[]; total: number }>(url)
  const connections = useProjectData<Connection[]>('/connections')
  const matching = connections.data?.filter((c) => c.db_type === dataset.db_type && c.schema_synced_at) ?? []
  const { stats } = dataset

  const upload = useAction((b, file: File) => api.upload<Dataset>(`${b}${base}/upload`, file), { success: (d) => `Uploaded. The dataset now has ${d.stats.total} examples.` })
  const validate = useAction((b, _: void) => api.post<Dataset>(`${b}${base}/validate${query({ connection_id: checkAgainst })}`), { success: (d) => (d.stats.issues ? `${d.stats.issues} examples have problems` : 'No problems found') })
  const dedupe = useAction((b, _: void) => api.post<{ removed: number }>(`${b}${base}/deduplicate`), { success: (r) => `${r.removed} duplicates removed` })
  const split = useAction((b, body: { train: number; validation: number }) => api.post(`${b}${base}/split`, body), { success: 'Dataset split', onSuccess: () => setSplitForm(null) })
  const remove = useAction((b, id: number) => api.delete(`${b}${base}/examples/${id}`), { success: 'Example deleted' })
  const removeAll = useAction((b, _: void) => api.delete(`${b}${base}`), { success: 'Dataset deleted', onSuccess: onDeleted })
  const exportFile = useAction((b, format: string) => api.download(`${b}${base}/export?format=${format}`, `${dataset.name}.${format}`))

  return (
    <div className="space-y-5">
      <div className="card space-y-5 p-5">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="mr-auto text-lg font-semibold">{dataset.name} <span className="text-sm font-normal text-dim">{DB_LABELS[dataset.db_type]}</span></h2>
          <FileButton label="Upload CSV or JSON" accept=".csv,.json" busy={upload.isPending} onFile={(f) => upload.mutate(f)} />
          <Button icon={Plus} onClick={() => setExample({})}>Add example</Button>
          <Button icon={SplitIcon} disabled={!stats.total} onClick={() => setSplitForm({ train: 80, validation: 10 })}>Split</Button>
          <IconButton icon={Trash2} danger label="Delete dataset" onClick={async () => { if (await confirm({ title: `Delete ${dataset.name}?`, action: 'Delete dataset', danger: true, body: `All ${stats.total} examples are deleted. Trained models are kept.` })) removeAll.mutate() }} />
        </div>
        {stats.total > 0 && <>
          <div>
            <div className="flex h-2 overflow-hidden rounded-full bg-raised">{SPLITS.map((s, i) => <div key={s} style={{ width: `${((stats.splits[s] ?? 0) / stats.total) * 100}%`, background: ['#8473ff', '#f0b35a', '#4cc9a0', '#3b4a70'][i] }} />)}</div>
            <p className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-dim">{SPLITS.map((s) => <span key={s}>{s}: <strong className="text-text">{stats.splits[s] ?? 0}</strong></span>)}</p>
          </div>
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-5">{[['Examples', stats.total], ['With problems', stats.issues], ['Duplicates', stats.duplicates], ['In Gujarati', stats.gujarati], ['Average SQL length', stats.avg_sql_length]].map(([k, v]) => <div key={k}><dt className="text-xs text-dim">{k}</dt><dd className="text-lg font-semibold tabular-nums">{v}</dd></div>)}</dl>
          {Object.keys(stats.sql_features).length > 0 && <p className="flex flex-wrap items-center gap-1.5 text-xs text-dim">SQL features: {Object.entries(stats.sql_features).map(([k, v]) => <Badge key={k}>{k} {v}</Badge>)}</p>}
          <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
            <select className="input w-auto" aria-label="Check table names against" value={checkAgainst} onChange={(e) => setCheckAgainst(e.target.value)}><option value="">Syntax and safety only</option>{matching.map((c) => <option key={c.id} value={c.id}>Also check names in {c.name}</option>)}</select>
            <Button icon={ShieldCheck} busy={validate.isPending} onClick={() => validate.mutate()}>Validate</Button>
            <Button icon={CopyMinus} disabled={!stats.duplicates} busy={dedupe.isPending} onClick={() => dedupe.mutate()}>Remove duplicates</Button>
            <span className="ml-auto flex gap-2"><Button variant="ghost" icon={Download} onClick={() => exportFile.mutate('csv')}>CSV</Button><Button variant="ghost" icon={Download} onClick={() => exportFile.mutate('json')}>JSON</Button></span>
          </div>
        </>}
      </div>
      <div className="card">
        <div className="flex flex-wrap items-center gap-4 border-b border-line p-4">
          <input type="search" className="input max-w-72" aria-label="Search examples" placeholder="Search examples" value={search} onChange={(e) => { setSearch(e.target.value); setOffset(0) }} />
          <Check label="Only with problems" checked={onlyIssues} onChange={(v) => { setOnlyIssues(v); setOffset(0) }} />
        </div>
        <Loaded query={examples}>
          {({ items, total }) => items.length === 0
            ? <Empty icon={FlaskConical} title={stats.total ? 'No matching examples' : 'Add question and SQL pairs'}>{!stats.total && <>Upload a file with <code className="font-mono">question</code> and <code className="font-mono">sql</code> columns, or add pairs one by one.</>}</Empty>
            : <><div className="overflow-x-auto"><table className="table-base min-w-[760px]">
                <thead><tr><th className="w-2/5">Question</th><th>SQL</th><th>Split</th><th className="w-20"><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>{items.map((e) => <tr key={e.id}>
                  <td>{e.question}{e.issue && <p className="mt-1 text-xs text-bad">{e.issue}</p>}</td>
                  <td><SqlView sql={e.sql} className="line-clamp-4 text-xs!" /></td>
                  <td><Badge tone={SPLIT_TONE[e.split]}>{e.split}</Badge></td>
                  <td><span className="flex"><IconButton icon={Pencil} label="Edit example" onClick={() => setExample(e)} /><IconButton icon={Trash2} danger label="Delete example" onClick={async () => { if (await confirm({ title: 'Delete this example?', action: 'Delete', danger: true, body: e.question })) remove.mutate(e.id) }} /></span></td>
                </tr>)}</tbody>
              </table></div><Pager total={total} offset={offset} size={SIZE} onChange={setOffset} /></>}
        </Loaded>
      </div>
      {example && <ExampleForm dataset={dataset} example={example} onClose={() => setExample(null)} />}
      {splitForm && <Modal title="Split dataset" onClose={() => setSplitForm(null)} footer={<><Button onClick={() => setSplitForm(null)}>Cancel</Button><Button variant="primary" busy={split.isPending} disabled={splitForm.train + splitForm.validation > 100 || splitForm.train < 1 || splitForm.validation < 1} onClick={() => split.mutate(splitForm)}>Split</Button></>}>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Train %"><input className="input" type="number" min={1} max={99} value={splitForm.train} onChange={(e) => setSplitForm({ ...splitForm, train: Number(e.target.value) })} /></Field>
          <Field label="Validation %"><input className="input" type="number" min={1} max={99} value={splitForm.validation} onChange={(e) => setSplitForm({ ...splitForm, validation: Number(e.target.value) })} /></Field>
          <Field label="Test %"><input className="input" disabled value={Math.max(0, 100 - splitForm.train - splitForm.validation)} /></Field>
        </div>
        <p className="mt-4 text-dim">This replaces the current split. Repeated questions stay together, and examples with other problems are left out.</p>
      </Modal>}
    </div>
  )
}

export function DatasetsPage() {
  const datasets = useProjectData<Dataset[]>('/datasets')
  const connections = useProjectData<Connection[]>('/connections')
  const [openId, setOpenId] = useState<number | null>(null)
  const [form, setForm] = useState<{ name: string; db_type: DbType } | null>(null)
  const create = useAction((base, body: { name: string; db_type: DbType }) => api.post<Dataset>(`${base}/datasets`, body), { success: 'Dataset created', onSuccess: (d) => { setForm(null); setOpenId(d.id) } })
  const current = datasets.data?.find((d) => d.id === openId) ?? datasets.data?.[0]
  const add = <Button variant="primary" icon={Plus} onClick={() => setForm({ name: '', db_type: connections.data?.[0]?.db_type ?? 'mssql' })}>New dataset</Button>
  return (
    <Page title="Datasets" description="Question and SQL pairs for training and evaluating models."
      actions={<>{current && datasets.data!.length > 1 && <select className="input w-auto" aria-label="Dataset" value={current.id} onChange={(e) => setOpenId(Number(e.target.value))}>{datasets.data!.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>}{add}</>}>
      <Loaded query={datasets}>{() => current ? <DatasetView key={current.id} dataset={current} onDeleted={() => setOpenId(null)} /> : <div className="card"><Empty icon={FlaskConical} title="Create a dataset" action={add}>You need one to train a custom model or to compare models.</Empty></div>}</Loaded>
      {form && <Modal title="New dataset" onClose={() => setForm(null)} footer={<><Button onClick={() => setForm(null)}>Cancel</Button><Button variant="primary" type="submit" form="dataset-form" busy={create.isPending}>Create dataset</Button></>}>
        <form id="dataset-form" className="space-y-4" onSubmit={(e) => { e.preventDefault(); create.mutate(form) }}>
          <Field label="Name"><input className="input" required maxLength={120} autoFocus value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="SQL dialect" hint="All SQL in the dataset is checked against this dialect."><select className="input" value={form.db_type} onChange={(e) => setForm({ ...form, db_type: e.target.value as DbType })}>{Object.entries(DB_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
        </form>
      </Modal>}
    </Page>
  )
}
