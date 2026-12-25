import { ArrowRight, MessageSquareCode } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Badge, Empty, Loaded, Page, StatusBadge } from '@/components/ui'
import { useProjectData, useProjectId } from '@/hooks/useApi'
import { ago, DB_LABELS, duration, percent, PROVIDER_LABELS } from '@/services/format'
import type { Dashboard } from '@/types'

export const CHART_TOOLTIP = {
  contentStyle: { background: '#171f33', border: '1px solid #232d45', borderRadius: 8, color: '#e7ebf5' },
  cursor: { fill: '#ffffff08' },
}

function Panel({ title, to, children, className = '' }: { title: string; to?: string; children: ReactNode; className?: string }) {
  const id = useProjectId()
  return (
    <section className={`card flex min-w-0 flex-col ${className}`}>
      <header className="flex items-center justify-between px-5 pt-4 pb-3">
        <h2 className="font-semibold">{title}</h2>
        {to && <Link to={`/p/${id}/${to}`} className="flex items-center gap-1 text-xs text-blue hover:underline">Open <ArrowRight className="size-3" /></Link>}
      </header>
      {children}
    </section>
  )
}

export function DashboardPage() {
  const id = useProjectId()
  const dashboard = useProjectData<Dashboard>('/dashboard')
  return (
    <Page title="Dashboard" description="Activity and health for this project.">
      <Loaded query={dashboard} height="h-36">
        {({ totals, activity, by_model, connections, models, recent, statuses }) => (
          <div className="space-y-5">
            <div className="card grid overflow-hidden md:grid-cols-[1.3fr_3fr]">
              <div className="bg-gradient-to-br from-violet/25 via-blue/10 to-transparent p-6">
                <p className="text-dim">Queries that passed validation</p>
                <p className="mt-1 text-4xl font-semibold tracking-tight">{totals.success_rate === null ? 'No data yet' : percent(totals.success_rate)}</p>
                <p className="mt-2 text-xs text-dim">{statuses.valid ?? 0} valid, {statuses.invalid ?? 0} invalid, {statuses.error ?? 0} errors. Clarifying questions are not counted.</p>
              </div>
              <dl className="grid grid-cols-2 gap-px border-t border-line bg-line sm:grid-cols-4 md:border-t-0 md:border-l">
                {[['Queries generated', totals.queries], ['Connections', totals.connections], ['Tables imported', totals.tables], ['AI models', totals.models]].map(([label, value]) => (
                  <div key={label} className="flex flex-col-reverse justify-center gap-1 bg-panel p-5"><dt className="text-dim">{label}</dt><dd className="text-2xl font-semibold tabular-nums">{value}</dd></div>
                ))}
              </dl>
            </div>

            <div className="grid gap-5 lg:grid-cols-3">
              <Panel title="Last 14 days" className="lg:col-span-2">
                {totals.queries === 0
                  ? <Empty icon={MessageSquareCode} title="No questions asked yet" action={<Link to={`/p/${id}/studio`} className="font-medium text-blue underline underline-offset-4">Open Query Studio</Link>} />
                  : <div className="h-64 px-2 pb-3">
                      <ResponsiveContainer>
                        <BarChart data={activity.map((d) => ({ ...d, day: new Date(`${d.date}T00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' }) }))}>
                          <CartesianGrid vertical={false} stroke="#232d45" />
                          <XAxis dataKey="day" stroke="#9aa6c0" fontSize={11} tickLine={false} axisLine={false} minTickGap={16} />
                          <YAxis allowDecimals={false} width={32} stroke="#9aa6c0" fontSize={11} tickLine={false} axisLine={false} />
                          <Tooltip {...CHART_TOOLTIP} />
                          <Bar dataKey="valid" name="Valid" stackId="a" fill="#8473ff" maxBarSize={28} />
                          <Bar dataKey="other" name="Other" stackId="a" fill="#3b4a70" maxBarSize={28} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>}
              </Panel>
              <Panel title="Models used">
                <ul className="space-y-4 px-5 pb-5">
                  {by_model.length === 0 && <li className="text-dim">Usage appears here after the first question.</li>}
                  {by_model.map((m) => (
                    <li key={m.model}>
                      <div className="flex justify-between gap-3"><span className="truncate font-medium">{m.model}</span><span className="text-dim">{m.queries}</span></div>
                      <p className="text-xs text-dim">{m.valid} valid, {duration(m.avg_ms)} on average</p>
                    </li>
                  ))}
                </ul>
              </Panel>
            </div>

            <div className="grid gap-5 lg:grid-cols-2">
              <Panel title="Database connections" to="connections">
                <ul className="divide-y divide-line/60 border-t border-line/60">
                  {connections.length === 0 && <li className="px-5 py-4 text-dim">No databases connected.</li>}
                  {connections.map((c) => <li key={c.id} className="flex items-center gap-3 px-5 py-3"><span className="min-w-0 flex-1"><span className="block truncate font-medium">{c.name}</span><span className="text-xs text-dim">{DB_LABELS[c.db_type]}, {c.tables} tables</span></span><StatusBadge status={c.status} /></li>)}
                </ul>
              </Panel>
              <Panel title="AI models" to="models">
                <ul className="divide-y divide-line/60 border-t border-line/60">
                  {models.length === 0 && <li className="px-5 py-4 text-dim">No models configured.</li>}
                  {models.map((m) => <li key={m.id} className="flex items-center gap-3 px-5 py-3"><span className="min-w-0 flex-1"><span className="block truncate font-medium">{m.name}</span><span className="text-xs text-dim">{PROVIDER_LABELS[m.provider]}</span></span>{m.is_active && <Badge tone="info">Active</Badge>}<StatusBadge status={m.health} /></li>)}
                </ul>
              </Panel>
            </div>

            {recent.length > 0 && (
              <Panel title="Recent questions" to="history">
                <ul className="divide-y divide-line/60 border-t border-line/60">
                  {recent.map((h) => (
                    <li key={h.id}><Link to={`/p/${id}/studio?h=${h.id}`} className="flex items-center gap-4 px-5 py-3 hover:bg-raised/50">
                      <span className="min-w-0 flex-1 truncate">{h.question}</span><span className="hidden text-xs text-dim sm:block">{h.connection_name}</span><span className="text-xs text-dim">{ago(h.created_at)}</span><StatusBadge status={h.status} />
                    </Link></li>
                  ))}
                </ul>
              </Panel>
            )}
          </div>
        )}
      </Loaded>
    </Page>
  )
}
