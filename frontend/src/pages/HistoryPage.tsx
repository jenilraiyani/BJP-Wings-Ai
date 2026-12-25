import { Bookmark, Copy, Download, History, MessageSquareCode, Trash2 } from 'lucide-react'
import { useDeferredValue, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Pager } from '@/components/Pager'
import { SqlView } from '@/components/Sql'
import { Button, Check, Empty, IconButton, Loaded, Notice, Page, StatusBadge } from '@/components/ui'
import { useFeedback } from '@/contexts/FeedbackContext'
import { useAction, useProjectData, useProjectId } from '@/hooks/useApi'
import { api, query } from '@/services/api'
import { dateTime, duration } from '@/services/format'
import type { Connection, HistoryEntry, Model } from '@/types'

const SIZE = 25

export function HistoryPage() {
  const projectId = useProjectId()
  const navigate = useNavigate()
  const { toast, confirm } = useFeedback()
  const [filters, setFilters] = useState({ search: '', status: '', connection_id: '', model_id: '', since: '', until: '', saved: false })
  const [offset, setOffset] = useState(0)
  const set = (change: Partial<typeof filters>) => { setFilters({ ...filters, ...change }); setOffset(0) }
  const active = { ...filters, saved: filters.saved || null }
  const url = useDeferredValue(`/history${query({ ...active, limit: SIZE, offset })}`)
  const history = useProjectData<{ items: HistoryEntry[]; total: number }>(url)
  const connections = useProjectData<Connection[]>('/connections')
  const models = useProjectData<Model[]>('/models')
  const remove = useAction((base, id: number) => api.delete(`${base}/history/${id}`), { success: 'Entry deleted' })
  const exportFile = useAction((base, format: 'csv' | 'json') => api.download(`${base}/history/export${query({ ...active, format })}`, `query-history.${format}`))
  const filtered = Object.values(filters).some(Boolean)

  return (
    <Page title="Query history" description="Every question and the SQL it produced. Result rows are never stored."
      actions={<><Button icon={Download} onClick={() => exportFile.mutate('csv')}>Export CSV</Button><Button icon={Download} onClick={() => exportFile.mutate('json')}>Export JSON</Button></>}>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <input type="search" className="input max-w-72" aria-label="Search history" placeholder="Search questions and SQL" value={filters.search} onChange={(e) => set({ search: e.target.value })} />
        <select className="input w-auto" aria-label="Status" value={filters.status} onChange={(e) => set({ status: e.target.value })}><option value="">Any status</option><option value="valid">Valid</option><option value="invalid">Invalid</option><option value="clarification">Needs detail</option><option value="error">Error</option></select>
        <select className="input w-auto" aria-label="Database" value={filters.connection_id} onChange={(e) => set({ connection_id: e.target.value })}><option value="">Any database</option>{connections.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
        <select className="input w-auto" aria-label="Model" value={filters.model_id} onChange={(e) => set({ model_id: e.target.value })}><option value="">Any model</option>{models.data?.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>
        <input type="date" className="input w-auto" aria-label="From date" value={filters.since} onChange={(e) => set({ since: e.target.value })} />
        <input type="date" className="input w-auto" aria-label="To date" value={filters.until} onChange={(e) => set({ until: e.target.value })} />
        <Check label="Saved only" checked={filters.saved} onChange={(saved) => set({ saved })} />
      </div>
      <Loaded query={history} rows={5}>
        {({ items, total }) => (
          <div className="card">
            {items.length === 0
              ? <Empty icon={History} title={filtered ? 'No matching queries' : 'No history yet'}>{filtered ? 'Try fewer filters.' : 'Questions you ask in Query Studio appear here.'}</Empty>
              : <ul className="divide-y divide-line/60">
                  {items.map((h) => (
                    <li key={h.id}>
                      <details className="group">
                        <summary className="flex list-none items-center gap-4 px-4 py-3 hover:bg-raised/40">
                          {h.saved && <Bookmark className="size-4 shrink-0 fill-violet text-violet" aria-label="Saved" />}
                          <span className="min-w-0 flex-1 truncate group-open:whitespace-normal">{h.question}</span>
                          <span className="hidden w-40 truncate text-xs text-dim md:block">{h.connection_name}</span>
                          <span className="hidden text-xs whitespace-nowrap text-dim sm:block">{dateTime(h.created_at)}</span>
                          <StatusBadge status={h.status} />
                        </summary>
                        <div className="space-y-3 px-4 pb-4">
                          {h.sql && <SqlView sql={h.sql} className="rounded-lg bg-ink p-4" />}
                          {(h.clarification || h.error) && <Notice>{h.clarification || h.error}</Notice>}
                          {h.validation?.errors.map((e) => <Notice key={e} tone="bad">{e}</Notice>)}
                          <div className="flex flex-wrap items-center gap-2">
                            <p className="mr-auto text-xs text-dim">
                              {h.model_label}, {h.prompt_name}{h.prompt_version && ` v${h.prompt_version}`}, {duration(h.generation_ms)}.{' '}
                              {h.execution ? (h.execution.ok ? `Run: ${h.execution.row_count} rows in ${duration(h.execution.elapsed_ms ?? 0)}.` : `Run failed: ${h.execution.error}`) : 'Not run.'}
                            </p>
                            {h.sql && <Button small icon={Copy} onClick={() => navigator.clipboard.writeText(h.sql).then(() => toast('SQL copied'), () => toast('The browser blocked copying.', 'bad'))}>Copy SQL</Button>}
                            {h.connection_id && <Button small icon={MessageSquareCode} onClick={() => navigate(`/p/${projectId}/studio?h=${h.id}`)}>Open in Studio</Button>}
                            <IconButton icon={Trash2} danger label="Delete entry" onClick={async () => { if (await confirm({ title: 'Delete this entry?', action: 'Delete', danger: true, body: h.question })) remove.mutate(h.id) }} />
                          </div>
                        </div>
                      </details>
                    </li>
                  ))}
                </ul>}
            <Pager total={total} offset={offset} size={SIZE} onChange={setOffset} />
          </div>
        )}
      </Loaded>
    </Page>
  )
}
