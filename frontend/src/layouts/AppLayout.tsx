import { useQuery } from '@tanstack/react-query'
import {
  BrainCircuit, ChartNoAxesCombined, Database, FlaskConical, FolderKanban, History, LayoutDashboard, Menu, MessageSquareCode,
  PanelLeftClose, PanelLeftOpen, ScrollText, Table2, TestTubeDiagonal, X,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Button, IconButton, Notice } from '@/components/ui'
import { useProjectId } from '@/hooks/useApi'
import { api } from '@/services/api'
import type { Project } from '@/types'

const NAV = [
  { group: 'Work', items: [
    { to: 'studio', label: 'Query Studio', icon: MessageSquareCode },
    { to: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { to: 'history', label: 'Query history', icon: History },
  ] },
  { group: 'Configure', items: [
    { to: 'connections', label: 'Connections', icon: Database },
    { to: 'schema', label: 'Schema explorer', icon: Table2 },
    { to: 'prompts', label: 'Prompt studio', icon: ScrollText },
    { to: 'models', label: 'Model manager', icon: BrainCircuit },
  ] },
  { group: 'Improve', items: [
    { to: 'datasets', label: 'Datasets', icon: FlaskConical },
    { to: 'training', label: 'Training', icon: ChartNoAxesCombined },
    { to: 'evaluation', label: 'Evaluation', icon: TestTubeDiagonal },
  ] },
]

export function AppLayout() {
  const id = useProjectId()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('qc-collapsed') === '1')
  const [open, setOpen] = useState(false)
  const projects = useQuery({ queryKey: ['projects'], queryFn: () => api.get<Project[]>('/projects') })
  const project = projects.data?.find((p) => p.id === id)

  useEffect(() => setOpen(false), [pathname])
  useEffect(() => localStorage.setItem('qc-collapsed', collapsed ? '1' : '0'), [collapsed])

  if (projects.data && !project) {
    return <div className="mx-auto max-w-md space-y-4 p-10"><Notice>This project does not exist.</Notice><Link to="/" className="text-blue underline">See all projects</Link></div>
  }

  const section = pathname.split('/')[3] ?? 'studio'
  const narrow = collapsed && !open
  return (
    <div className="flex h-dvh overflow-hidden">
      {open && <button aria-label="Close menu" className="fixed inset-0 z-30 bg-black/60 lg:hidden" onClick={() => setOpen(false)} />}
      <aside className={`fixed inset-y-0 left-0 z-40 flex flex-col border-r border-line bg-panel transition-[width,translate] duration-200 lg:static lg:translate-x-0 ${open ? 'translate-x-0' : '-translate-x-full max-lg:invisible'} ${narrow ? 'w-16' : 'w-60'}`}>
        <div className="flex h-14 items-center gap-2.5 px-4">
          <Link to="/" className="flex min-w-0 items-center gap-2.5" aria-label="All projects">
            <img src="/icon.svg" alt="" className="size-8" />
            {!narrow && <span className="truncate text-base font-semibold tracking-tight">QueryCraft AI</span>}
          </Link>
          {open && <span className="ml-auto lg:hidden"><IconButton icon={X} label="Close menu" onClick={() => setOpen(false)} /></span>}
        </div>
        <div className="px-3 pt-1 pb-3">
          {narrow
            ? <IconButton icon={FolderKanban} label={`Project: ${project?.name ?? ''}`} onClick={() => navigate('/')} />
            : (
              <select aria-label="Project" className="input font-medium" value={id}
                onChange={(e) => navigate(e.target.value === 'all' ? '/' : `/p/${e.target.value}/${section}`)}>
                {projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                <option value="all">Manage projects…</option>
              </select>
            )}
        </div>
        <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-2">
          {NAV.map(({ group, items }) => (
            <div key={group}>
              {!narrow && <p className="mb-1.5 px-2.5 text-xs text-dim/80">{group}</p>}
              {items.map(({ to, label, icon: Icon }) => (
                <NavLink key={to} to={`/p/${id}/${to}`} title={narrow ? label : undefined} aria-label={label}
                  className={({ isActive }) => `mb-0.5 flex h-9 items-center gap-3 rounded-lg px-2.5 transition-colors ${isActive ? 'bg-violet/15 font-medium text-text [&>svg]:text-violet' : 'text-dim hover:bg-raised hover:text-text'}`}>
                  <Icon className="size-[18px] shrink-0" />{!narrow && label}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="hidden border-t border-line p-3 lg:block">
          <Button variant="ghost" small icon={collapsed ? PanelLeftOpen : PanelLeftClose} onClick={() => setCollapsed(!collapsed)}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}>{!narrow && 'Collapse'}</Button>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex h-12 shrink-0 items-center gap-2 border-b border-line bg-panel px-3 lg:hidden">
          <IconButton icon={Menu} label="Open menu" onClick={() => setOpen(true)} />
          <span className="truncate font-medium">{project?.name}</span>
        </div>
        {/* Keyed by project so no page state carries over between projects. */}
        <main key={id} className="min-h-0 flex-1 overflow-y-auto"><Outlet /></main>
      </div>
    </div>
  )
}
