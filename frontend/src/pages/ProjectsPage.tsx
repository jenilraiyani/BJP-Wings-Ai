import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, FolderPlus, Pencil, Plus, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Button, Empty, Field, IconButton, Loaded, Modal } from '@/components/ui'
import { useFeedback } from '@/contexts/FeedbackContext'
import { api } from '@/services/api'
import { dateTime } from '@/services/format'
import type { Project } from '@/types'

export function ProjectsPage() {
  const client = useQueryClient()
  const navigate = useNavigate()
  const { toast, confirm } = useFeedback()
  const [editing, setEditing] = useState<Partial<Project> | null>(null)
  const projects = useQuery({ queryKey: ['projects'], queryFn: () => api.get<Project[]>('/projects') })
  const refresh = () => client.invalidateQueries({ queryKey: ['projects'] })
  const onError = (error: Error) => toast(error.message, 'bad')

  const save = useMutation({
    mutationFn: (p: Partial<Project>) => {
      const body = { name: p.name, description: p.description ?? '' }
      return p.id ? api.put<Project>(`/projects/${p.id}`, body) : api.post<Project>('/projects', body)
    },
    onSuccess: async (saved, input) => {
      await refresh()
      setEditing(null)
      if (!input.id) navigate(`/p/${saved.id}/connections`)
    },
    onError,
  })
  const remove = useMutation({ mutationFn: (id: number) => api.delete(`/projects/${id}`), onSuccess: () => { toast('Project deleted'); refresh() }, onError })

  async function askDelete(p: Project) {
    if (await confirm({
      title: `Delete ${p.name}?`, action: 'Delete project', danger: true,
      body: 'Its connections, prompts, models, datasets and query history will be deleted. Your actual databases are not touched.',
    })) remove.mutate(p.id)
  }

  return (
    <div className="mx-auto min-h-dvh max-w-5xl px-5 py-10 sm:py-16">
      <header className="mb-10 flex flex-wrap items-center justify-between gap-6">
        <div className="flex items-center gap-4">
          <img src="/icon.svg" alt="" className="size-12" />
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">QueryCraft AI</h1>
            <p className="text-dim">Ask your databases questions in English or ગુજરાતી.</p>
          </div>
        </div>
        <Button variant="primary" icon={Plus} onClick={() => setEditing({})}>New project</Button>
      </header>
      <Loaded query={projects} height="h-36">
        {(list) => list.length === 0
          ? <div className="card"><Empty icon={FolderPlus} title="Create your first project"
              action={<Button variant="primary" icon={Plus} onClick={() => setEditing({})}>New project</Button>}>
              A project keeps one database's connections, prompts, models and history separate from everything else.
            </Empty></div>
          : (
            <ul className="grid gap-4 sm:grid-cols-2">
              {list.map((p) => (
                <li key={p.id} className="card group relative flex min-h-36 flex-col p-5 transition-colors hover:border-violet/50">
                  <Link to={`/p/${p.id}/studio`} className="text-lg font-semibold after:absolute after:inset-0 after:rounded-xl">{p.name}</Link>
                  <p className="mt-1 line-clamp-2 text-dim">{p.description || 'No description'}</p>
                  <div className="mt-auto flex items-center gap-1 pt-4">
                    <span className="mr-auto text-xs text-dim">Created {dateTime(p.created_at)}</span>
                    <span className="relative z-10 flex">
                      <IconButton icon={Pencil} label={`Edit ${p.name}`} onClick={() => setEditing(p)} />
                      <IconButton icon={Trash2} danger label={`Delete ${p.name}`} onClick={() => askDelete(p)} />
                    </span>
                    <ArrowRight className="size-4 text-dim transition-transform group-hover:translate-x-1 group-hover:text-violet" />
                  </div>
                </li>
              ))}
            </ul>
          )}
      </Loaded>
      {editing && (
        <Modal title={editing.id ? 'Edit project' : 'New project'} onClose={() => setEditing(null)}
          footer={<><Button onClick={() => setEditing(null)}>Cancel</Button>
            <Button variant="primary" type="submit" form="project-form" busy={save.isPending}>{editing.id ? 'Save changes' : 'Create project'}</Button></>}>
          <form id="project-form" className="space-y-4" onSubmit={(e: FormEvent) => { e.preventDefault(); save.mutate(editing) }}>
            <Field label="Name"><input className="input" required maxLength={120} autoFocus value={editing.name ?? ''} placeholder="Voter database"
              onChange={(e) => setEditing({ ...editing, name: e.target.value })} /></Field>
            <Field label="Description (optional)"><textarea className="input" rows={3} maxLength={2000} value={editing.description ?? ''}
              onChange={(e) => setEditing({ ...editing, description: e.target.value })} /></Field>
          </form>
        </Modal>
      )}
    </div>
  )
}
