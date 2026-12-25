import { BrainCircuit, ChartNoAxesCombined, Play, Square, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Badge, Button, Empty, Field, IconButton, Loaded, Modal, Notice, Page, Progress, StatusBadge } from '@/components/ui'
import { useFeedback } from '@/contexts/FeedbackContext'
import { useAction, useProjectData } from '@/hooks/useApi'
import { CHART_TOOLTIP } from '@/pages/DashboardPage'
import { api } from '@/services/api'
import { dateTime, isActive, percent } from '@/services/format'
import type { Dataset, TrainingRun } from '@/types'

const ARCHITECTURES: Record<string, { label: string; hint: string; defaults: Record<string, string> }> = {
  gru_attention: {
    label: 'GRU with attention (from scratch)',
    hint: 'Small and trains on a CPU. It learns only the patterns and values in your dataset, so treat it as a baseline.',
    defaults: { epochs: '40', batch_size: '16', learning_rate: '0.003' },
  },
  hf_seq2seq: {
    label: 'Fine-tune a Hugging Face model',
    hint: 'Starts from a pretrained encoder-decoder such as T5. Better results, but slow without a GPU. The base model is downloaded once.',
    defaults: { epochs: '10', batch_size: '8', learning_rate: '0.0003' },
  },
}
const NUMBERS: [string, string, Partial<{ min: number; max: number; step: string }>][] = [
  ['epochs', 'Epochs', { min: 1, max: 500 }], ['batch_size', 'Batch size', { min: 1, max: 256 }],
  ['learning_rate', 'Learning rate', { min: 0, max: 1, step: 'any' }], ['seed', 'Random seed', {}],
]
const GRU_NUMBERS: typeof NUMBERS = [
  ['embedding_size', 'Embedding size', { min: 16, max: 1024 }], ['hidden_size', 'Hidden size', { min: 16, max: 2048 }],
  ['dropout', 'Dropout', { min: 0, max: 0.99, step: 'any' }],
]

function StartForm({ datasets, onClose, onStarted }: { datasets: Dataset[]; onClose: () => void; onStarted: (id: number) => void }) {
  const [name, setName] = useState('')
  const [datasetId, setDatasetId] = useState(datasets[0].id)
  const [architecture, setArchitecture] = useState('gru_attention')
  const [params, setParams] = useState<Record<string, string>>({
    ...ARCHITECTURES.gru_attention.defaults, seed: '42', embedding_size: '128', hidden_size: '256', dropout: '0.2', device: 'auto', base_model: 'google-t5/t5-small',
  })
  const readiness = useProjectData<{ ready: boolean; problems: string[]; train: number; validation: number; test: number }>(`/training/readiness/${datasetId}`)
  const start = useAction((base, _: void) => api.post<TrainingRun>(`${base}/training`, {
    name, dataset_id: datasetId, architecture,
    params: Object.fromEntries(Object.entries(params).map(([k, v]) => [k, k === 'device' || k === 'base_model' ? v : Number(v)])),
  }), { success: 'Training started', onSuccess: (r) => { onClose(); onStarted(r.id) } })
  const set = (key: string, value: string) => setParams({ ...params, [key]: value })
  const numbers = architecture === 'gru_attention' ? [...NUMBERS, ...GRU_NUMBERS] : NUMBERS
  return (
    <Modal title="Train a model" onClose={onClose} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" icon={Play} type="submit" form="training-form" disabled={!readiness.data?.ready} busy={start.isPending}>Start training</Button></>}>
      <form id="training-form" className="grid gap-4 sm:grid-cols-2" onSubmit={(e: FormEvent) => { e.preventDefault(); start.mutate() }}>
        <Field label="Run name"><input className="input" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} placeholder="Voter baseline" /></Field>
        <Field label="Dataset"><select className="input" value={datasetId} onChange={(e) => setDatasetId(Number(e.target.value))}>{datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
        <div className="sm:col-span-2">{readiness.data && (readiness.data.ready
          ? <Notice tone="good">Ready: {readiness.data.train} train, {readiness.data.validation} validation, {readiness.data.test} test examples.</Notice>
          : <Notice><ul className="space-y-1">{readiness.data.problems.map((p) => <li key={p}>{p}</li>)}</ul></Notice>)}</div>
        <Field label="Architecture" className="sm:col-span-2" hint={ARCHITECTURES[architecture].hint}>
          <select className="input" value={architecture} onChange={(e) => { setArchitecture(e.target.value); setParams({ ...params, ...ARCHITECTURES[e.target.value].defaults }) }}>{Object.entries(ARCHITECTURES).map(([k, a]) => <option key={k} value={k}>{a.label}</option>)}</select>
        </Field>
        {architecture === 'hf_seq2seq' && <Field label="Base model" className="sm:col-span-2" hint="Hub ID or local folder. Use a multilingual model such as google/mt5-small for Gujarati."><input className="input font-mono text-[13px]" required value={params.base_model} onChange={(e) => set('base_model', e.target.value)} /></Field>}
        {numbers.map(([key, label, limits]) => <Field key={key} label={label}><input className="input" type="number" required {...limits} value={params[key]} onChange={(e) => set(key, e.target.value)} /></Field>)}
        <Field label="Device"><select className="input" value={params.device} onChange={(e) => set('device', e.target.value)}><option value="auto">Automatic</option><option value="cpu">CPU</option><option value="cuda">NVIDIA GPU (CUDA)</option></select></Field>
      </form>
    </Modal>
  )
}

function Run({ run }: { run: TrainingRun }) {
  const { confirm } = useFeedback()
  const stop = useAction((base, _: void) => api.post(`${base}/training/${run.id}/cancel`), { success: 'Stopping after the current batch' })
  const register = useAction((base, _: void) => api.post(`${base}/training/${run.id}/register`), { success: 'Added to Model manager' })
  const remove = useAction((base, _: void) => api.delete(`${base}/training/${run.id}`), { success: 'Run deleted' })
  const total = Number(run.params.epochs)
  const saved = run.epochs.filter((e) => e.checkpoint)
  return (
    <div className="card min-w-0">
      <div className="flex flex-wrap items-center gap-3 border-b border-line p-5">
        <div className="mr-auto"><h2 className="text-lg font-semibold">{run.name}</h2><p className="text-xs text-dim">{ARCHITECTURES[run.architecture]?.label}, started {dateTime(run.created_at)}</p></div>
        <StatusBadge status={run.status} />
        {isActive(run.status) && <Button small variant="danger" icon={Square} busy={stop.isPending} onClick={() => stop.mutate()}>Stop</Button>}
        {run.status === 'completed' && (run.model_id ? <Badge tone="info">In Model manager</Badge> : <Button small variant="primary" icon={BrainCircuit} busy={register.isPending} onClick={() => register.mutate()}>Use as model</Button>)}
        {!isActive(run.status) && <IconButton icon={Trash2} danger label="Delete run" onClick={async () => { if (await confirm({ title: `Delete ${run.name}?`, action: 'Delete run', danger: true, body: 'Its checkpoint files are deleted from disk.' })) remove.mutate() }} />}
      </div>
      <div className="space-y-6 p-5">
        {isActive(run.status) && <div><Progress label="Training progress" value={run.epochs.length / total} /><p className="mt-2 text-xs text-dim">Epoch {run.epochs.length} of {total}</p></div>}
        {run.error && <Notice tone={run.status === 'failed' ? 'bad' : 'warn'}>{run.error}</Notice>}
        {run.metrics && <div>
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">{[['Exact match', percent(run.metrics.exact_match)], ['Valid syntax', percent(run.metrics.syntax_validity)], ['Best epoch', run.metrics.best_epoch], ['Best validation loss', run.metrics.best_validation_loss.toFixed(4)]].map(([k, v]) => <div key={k}><dt className="text-xs text-dim">{k}</dt><dd className="text-xl font-semibold tabular-nums">{v}</dd></div>)}</dl>
          <p className="mt-2 text-xs text-dim">Measured on {run.metrics.examples} {run.metrics.split} examples with the best checkpoint.{run.metrics.examples < 30 && ' That is a small sample, so expect the score to vary.'}</p>
        </div>}
        {run.epochs.length > 0 && <div className="h-64"><ResponsiveContainer><LineChart data={run.epochs}>
          <CartesianGrid vertical={false} stroke="#232d45" /><XAxis dataKey="epoch" stroke="#9aa6c0" fontSize={11} tickLine={false} /><YAxis width={44} stroke="#9aa6c0" fontSize={11} tickLine={false} axisLine={false} />
          <Tooltip {...CHART_TOOLTIP} labelFormatter={(e) => `Epoch ${e}`} /><Legend />
          <Line dataKey="train_loss" name="Train loss" stroke="#9484ff" strokeWidth={2} dot={run.epochs.length < 3} isAnimationActive={false} /><Line dataKey="validation_loss" name="Validation loss" stroke="#5b9bff" strokeWidth={2} dot={run.epochs.length < 3} isAnimationActive={false} />
        </LineChart></ResponsiveContainer></div>}
        {run.checkpoint && <div><h3 className="mb-1 font-medium">Checkpoint</h3><p className="font-mono text-xs break-all text-dim">{run.checkpoint}</p><p className="mt-1 text-xs text-dim">Updated at {saved.length} epochs, last at epoch {saved.at(-1)?.epoch}. The lowest validation loss is kept.</p></div>}
        <details open={isActive(run.status)}><summary className="font-medium">Training log</summary><pre className="mt-2 max-h-64 overflow-auto rounded-lg bg-ink p-4 font-mono text-xs leading-5 whitespace-pre-wrap text-dim">{run.logs.map((l) => `${new Date(l.at).toLocaleTimeString()}  ${l.message}`).join('\n') || 'Waiting to start'}</pre></details>
      </div>
    </div>
  )
}

export function TrainingPage() {
  const runs = useProjectData<TrainingRun[]>('/training', (data) => (data?.some((r) => isActive(r.status)) ? 1500 : false))
  const datasets = useProjectData<Dataset[]>('/datasets')
  const [openId, setOpenId] = useState<number | null>(null)
  const [starting, setStarting] = useState(false)
  const current = runs.data?.find((r) => r.id === openId) ?? runs.data?.[0]
  const add = <Button variant="primary" icon={Play} disabled={!datasets.data?.length} onClick={() => setStarting(true)}>Train a model</Button>
  return (
    <Page title="Training" description="Train your own question-to-SQL model with PyTorch on this computer. Scores appear only after a run really finishes." actions={add}>
      <Loaded query={runs} height="h-40">
        {(list) => !current
          ? <div className="card"><Empty icon={ChartNoAxesCombined} title="No training runs yet" action={add}>{datasets.data?.length ? 'Start with the GRU baseline to check your dataset.' : 'Create a dataset with question and SQL pairs first.'}</Empty></div>
          : <div className="grid items-start gap-5 lg:grid-cols-[240px_1fr]">
              <ul className="card p-2">{list.map((r) => <li key={r.id}><button onClick={() => setOpenId(r.id)} className={`flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left ${r.id === current.id ? 'bg-violet/15' : 'hover:bg-raised'}`}><span className="min-w-0 flex-1 truncate">{r.name}</span><StatusBadge status={r.status} /></button></li>)}</ul>
              <Run key={current.id} run={current} />
            </div>}
      </Loaded>
      {starting && datasets.data && <StartForm datasets={datasets.data} onClose={() => setStarting(false)} onStarted={setOpenId} />}
    </Page>
  )
}
