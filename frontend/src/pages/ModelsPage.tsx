import { Activity, BrainCircuit, Check, Download, Pencil, Plus, Power, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Badge, Button, Check as CheckBox, Empty, Field, IconButton, Loaded, Modal, Notice, Page, StatusBadge } from '@/components/ui'
import { useFeedback } from '@/contexts/FeedbackContext'
import { useAction, useProjectData } from '@/hooks/useApi'
import { api } from '@/services/api'
import { ago, PROVIDER_LABELS } from '@/services/format'
import type { Model, ModelPreset, ProviderType, TestResult } from '@/types'

const INFO: Record<ProviderType, { hint: string; model: string; endpoint?: string; key?: 'required' | 'optional'; local?: boolean; modelLabel: string }> = {
  gemini: { hint: 'Hosted by Google. Your question, prompt and table names are sent to Google. Row data is not.', modelLabel: 'Model name', model: 'Model ID from Google AI Studio', endpoint: 'https://generativelanguage.googleapis.com/v1beta', key: 'required' },
  openai: { hint: 'Any server with a /chat/completions endpoint: OpenAI, vLLM, LM Studio, OpenRouter and others.', modelLabel: 'Model name', model: 'Model ID on that server', endpoint: 'https://api.openai.com/v1', key: 'optional' },
  ollama: { hint: 'Runs on your own computer with no external API. Pull the model in Ollama first.', modelLabel: 'Model name', model: 'qwen2.5-coder:7b', endpoint: 'http://localhost:11434' },
  huggingface: { hint: 'Runs inside the QueryCraft server. A hub model is downloaded the first time it is tested, then works offline.', modelLabel: 'Model ID or local folder', model: 'Qwen/Qwen2.5-Coder-1.5B-Instruct', local: true },
  custom_pytorch: { hint: 'A checkpoint from the Training page. It maps questions straight to SQL and does not use Prompt Studio settings.', modelLabel: 'Checkpoint path', model: 'D:\\checkpoints\\best.pt', local: true },
}

interface Form {
  id?: number; name: string; provider: ProviderType; model_name: string; endpoint: string; api_key: string; hadKey: boolean
  temperature: string; max_output_tokens: string; context_length: string; top_p: string; json_mode: boolean; device: string
}
const BLANK: Form = {
  name: '', provider: 'gemini', model_name: '', endpoint: '', api_key: '', hadKey: false, temperature: '0',
  max_output_tokens: '2048', context_length: '32768', top_p: '', json_mode: true, device: 'auto',
}

function ModelForm({ initial, onClose }: { initial: Form; onClose: () => void }) {
  const [form, setForm] = useState(initial)
  const set = (change: Partial<Form>) => setForm({ ...form, ...change })
  const info = INFO[form.provider]
  const save = useAction((base, f: Form) => {
    const body = {
      name: f.name, provider: f.provider, model_name: f.model_name, endpoint: info.endpoint ? f.endpoint : '',
      api_key: f.api_key || null, temperature: Number(f.temperature), max_output_tokens: Number(f.max_output_tokens),
      context_length: Number(f.context_length),
      settings: { top_p: f.top_p ? Number(f.top_p) : null, json_mode: !info.local && f.json_mode, device: f.device },
    }
    return f.id ? api.put<Model>(`${base}/models/${f.id}`, body) : api.post<Model>(`${base}/models`, body)
  }, { success: 'Model saved. Test it to check that it responds.', onSuccess: onClose })

  return (
    <Modal title={form.id ? 'Edit model' : 'Add model'} onClose={onClose}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" type="submit" form="model-form" busy={save.isPending}>Save model</Button></>}>
      <form id="model-form" className="grid gap-4 sm:grid-cols-2" onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(form) }}>
        <Field label="Provider" className="sm:col-span-2" hint={info.hint}>
          <select className="input" value={form.provider} onChange={(e) => {
            const provider = e.target.value as ProviderType
            set({ provider, endpoint: '', ...(INFO[provider].local || provider === 'ollama' ? { context_length: '8192', max_output_tokens: '768' } : { context_length: '32768', max_output_tokens: '2048' }) })
          }}>
            {Object.entries(PROVIDER_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
        <Field label="Display name"><input className="input" required maxLength={120} value={form.name} onChange={(e) => set({ name: e.target.value })} placeholder="Main model" /></Field>
        <Field label={info.modelLabel}><input className="input font-mono text-[13px]" required value={form.model_name} onChange={(e) => set({ model_name: e.target.value })} placeholder={info.model} /></Field>
        {info.endpoint && <Field label="API endpoint" className={info.key ? '' : 'sm:col-span-2'} hint="Leave empty to use the default."><input className="input font-mono text-[13px]" type="url" value={form.endpoint} onChange={(e) => set({ endpoint: e.target.value })} placeholder={info.endpoint} /></Field>}
        {info.key && <Field label={info.key === 'required' ? 'API key' : 'API key (if needed)'} hint={form.hadKey ? 'Leave empty to keep the saved key.' : 'Stored encrypted.'}>
          <input className="input" type="password" autoComplete="new-password" required={info.key === 'required' && !form.hadKey} value={form.api_key} onChange={(e) => set({ api_key: e.target.value })} /></Field>}
        <Field label="Temperature" hint="0 gives the most consistent SQL."><input className="input" type="number" required min={0} max={2} step="any" value={form.temperature} onChange={(e) => set({ temperature: e.target.value })} /></Field>
        <Field label="Maximum output tokens"><input className="input" type="number" required min={16} max={65536} value={form.max_output_tokens} onChange={(e) => set({ max_output_tokens: e.target.value })} /></Field>
        <Field label="Context length" hint="Large schemas are trimmed to fit this."><input className="input" type="number" required min={512} max={2000000} value={form.context_length} onChange={(e) => set({ context_length: e.target.value })} /></Field>
        <Field label="Top P (optional)"><input className="input" type="number" min={0.01} max={1} step="any" value={form.top_p} onChange={(e) => set({ top_p: e.target.value })} /></Field>
        {info.local
          ? <Field label="Device"><select className="input" value={form.device} onChange={(e) => set({ device: e.target.value })}><option value="auto">Automatic</option><option value="cpu">CPU</option><option value="cuda">NVIDIA GPU (CUDA)</option></select></Field>
          : <div className="sm:col-span-2"><CheckBox label="Ask for JSON output" hint="Turn off if the server reports that response_format is not supported." checked={form.json_mode} onChange={(json_mode) => set({ json_mode })} /></div>}
      </form>
    </Modal>
  )
}

export function ModelsPage() {
  const models = useProjectData<Model[]>('/models')
  const presets = useProjectData<ModelPreset[]>('/models/presets')
  const { confirm } = useFeedback()
  const [form, setForm] = useState<Form | null>(null)
  const test = useAction((base, m: Model) => api.post<TestResult>(`${base}/models/${m.id}/test`).then((r) => { if (!r.ok) throw new Error(r.message); return r }), { success: (r) => r.message })
  const toggle = useAction((base, m: Model) => api.post<Model>(`${base}/models/${m.id}/${m.is_active ? 'deactivate' : 'activate'}`), { success: (m) => `${m.name} is ${m.is_active ? 'now active' : 'no longer active'}` })
  const remove = useAction((base, id: number) => api.delete(`${base}/models/${id}`), { success: 'Model deleted' })
  const download = useAction((base, preset: ModelPreset) => api.post<TestResult & { model: Model }>(`${base}/models/presets/${preset.id}/download`).then((r) => {
    if (!r.ok) throw new Error(r.message)
    return r
  }), { success: (r) => `${r.model.name} ready: ${r.message}` })
  const add = <Button variant="primary" icon={Plus} onClick={() => setForm(BLANK)}>Add model</Button>

  return (
    <Page title="Model manager" description="One model is active per project. Query Studio uses it unless you pick another." actions={add}>
      <div className="space-y-6">
        <Loaded query={models}>
          {(list) => list.length === 0
            ? <div className="card"><Empty icon={BrainCircuit} title="No models added yet" action={add}>Pick a local model below to download and use it, or add Gemini / Ollama / OpenAI-compatible manually.</Empty></div>
            : <ul className="grid gap-4 xl:grid-cols-2">
                {list.map((m) => (
                  <li key={m.id} className={`card p-5 ${m.is_active ? 'border-violet/60' : ''}`}>
                    <div className="flex items-start gap-3">
                      <div className="min-w-0 flex-1">
                        <h2 className="flex items-center gap-2 text-base font-semibold"><span className="truncate">{m.name}</span>{m.is_active && <Badge tone="info">Active</Badge>}</h2>
                        <p className="mt-0.5 text-dim">{PROVIDER_LABELS[m.provider]}</p>
                        <p className="mt-1 truncate font-mono text-xs text-dim" title={m.model_name}>{m.model_name}</p>
                      </div>
                      <StatusBadge status={m.health} />
                    </div>
                    {m.health_message && <div className="mt-3"><Notice tone={m.health === 'healthy' ? 'good' : 'bad'}>{m.health_message}</Notice></div>}
                    <div className="mt-4 flex flex-wrap items-center gap-2">
                      <span className="mr-auto text-xs text-dim">Checked {ago(m.last_checked_at)}</span>
                      <Button small icon={Activity} busy={test.isPending && test.variables?.id === m.id} onClick={() => test.mutate(m)}>Test</Button>
                      <Button small icon={Power} onClick={() => toggle.mutate(m)}>{m.is_active ? 'Deactivate' : 'Activate'}</Button>
                      <IconButton icon={Pencil} label={`Edit ${m.name}`} onClick={() => setForm({
                        id: m.id, name: m.name, provider: m.provider, model_name: m.model_name, endpoint: m.endpoint, api_key: '', hadKey: m.has_api_key,
                        temperature: String(m.temperature), max_output_tokens: String(m.max_output_tokens), context_length: String(m.context_length),
                        top_p: m.settings.top_p?.toString() ?? '', json_mode: !!m.settings.json_mode, device: m.settings.device ?? 'auto',
                      })} />
                      <IconButton icon={Trash2} danger label={`Delete ${m.name}`} onClick={async () => {
                        if (await confirm({ title: `Delete ${m.name}?`, action: 'Delete model', danger: true, body: 'Its settings and API key are deleted. Query history is kept.' })) remove.mutate(m.id)
                      }} />
                    </div>
                  </li>
                ))}
              </ul>}
        </Loaded>

        <section className="space-y-3">
          <div>
            <h2 className="text-base font-semibold">Available local models</h2>
            <p className="text-xs text-dim">Select any model to add and download it on this device. First-time download may take a few minutes.</p>
          </div>
          <Loaded query={presets} rows={1} height="h-28">
            {(list) => (
              <ul className="grid gap-4 md:grid-cols-3">
                {list.map((p) => {
                  const busy = download.isPending && download.variables?.id === p.id
                  const ready = p.installed && p.downloaded
                  return (
                    <li key={p.id} className="card flex flex-col p-4">
                      <div className="flex items-start justify-between gap-2">
                        <h3 className="font-semibold">{p.name}</h3>
                        <Badge tone={p.downloaded ? 'good' : 'dim'}>{p.downloaded ? 'Downloaded' : p.size}</Badge>
                      </div>
                      <p className="mt-1 truncate font-mono text-xs text-dim" title={p.model_name}>{p.model_name}</p>
                      <p className="mt-2 text-xs text-dim">{p.description}</p>
                      <div className="mt-auto flex items-center justify-between gap-2 pt-4">
                        <span className="text-xs text-dim">{p.installed ? 'Added' : 'Not added'}</span>
                        {ready
                          ? <Badge tone="info"><Check className="size-3" />Ready</Badge>
                          : <Button small variant={p.installed ? 'secondary' : 'primary'} icon={p.downloaded ? Plus : Download}
                              busy={busy} disabled={download.isPending && !busy} onClick={() => download.mutate(p)}>
                              {busy ? 'Downloading…' : p.downloaded ? 'Add' : p.installed ? 'Download' : 'Add & Download'}
                            </Button>}
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}
          </Loaded>
        </section>
      </div>
      {form && <ModelForm initial={form} onClose={() => setForm(null)} />}
    </Page>
  )
}
