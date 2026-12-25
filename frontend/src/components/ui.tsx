import { LoaderCircle, X, type LucideIcon } from 'lucide-react'
import { useEffect, useId, useRef, type ButtonHTMLAttributes, type ReactElement, type ReactNode } from 'react'
import { cloneElement } from 'react'

const VARIANTS = {
  primary: 'bg-gradient-to-r from-[#7463f5] to-[#4478f0] text-white hover:brightness-110',
  secondary: 'border border-line bg-raised text-text hover:border-[#3a486b]',
  ghost: 'text-dim hover:bg-raised hover:text-text',
  danger: 'border border-bad/40 bg-bad/10 text-bad hover:bg-bad/20',
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: keyof typeof VARIANTS; icon?: LucideIcon; busy?: boolean; small?: boolean
}
export function Button({ variant = 'secondary', icon: Icon, busy, small, children, className = '', disabled, ...rest }: ButtonProps) {
  return (
    <button type="button" disabled={disabled || busy} {...rest}
      className={`inline-flex shrink-0 items-center justify-center gap-2 rounded-lg font-medium whitespace-nowrap transition disabled:opacity-45 ${small ? 'min-h-8 px-2.5 text-xs' : 'min-h-9 px-3.5'} ${VARIANTS[variant]} ${className}`}>
      {busy ? <LoaderCircle className="size-4 animate-spin" /> : Icon && <Icon className="size-4" />}
      {children}
    </button>
  )
}

export function IconButton({ icon: Icon, label, busy, danger, ...rest }: Omit<ButtonProps, 'variant' | 'children'> & { icon: LucideIcon; label: string; danger?: boolean }) {
  return (
    <button type="button" aria-label={label} title={label} {...rest} disabled={rest.disabled || busy}
      className={`inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-dim transition hover:bg-raised disabled:opacity-40 ${danger ? 'hover:text-bad' : 'hover:text-text'}`}>
      {busy ? <LoaderCircle className="size-4 animate-spin" /> : <Icon className="size-4" />}
    </button>
  )
}

export function Field({ label, hint, children, className = '' }: { label: string; hint?: ReactNode; children: ReactElement<{ id?: string }>; className?: string }) {
  const id = useId()
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1.5 block font-medium">{label}</label>
      {cloneElement(children, { id })}
      {hint && <p className="mt-1.5 text-xs text-dim">{hint}</p>}
    </div>
  )
}

export function Check({ label, hint, checked, onChange, disabled }: { label: ReactNode; hint?: ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <label className="flex cursor-pointer items-start gap-2.5">
      <input type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} className="mt-0.5 size-4 shrink-0 accent-violet" />
      <span>{label}{hint && <span className="mt-0.5 block text-xs text-dim">{hint}</span>}</span>
    </label>
  )
}

const TONES: Record<string, string> = {
  good: 'bg-good/12 text-good', bad: 'bg-bad/12 text-bad', warn: 'bg-warn/12 text-warn',
  info: 'bg-violet/15 text-[#b5aaff]', dim: 'bg-raised text-dim',
}
export function Badge({ tone = 'dim', children }: { tone?: keyof typeof TONES | string; children: ReactNode }) {
  return <span className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-xs font-medium whitespace-nowrap ${TONES[tone]}`}>{children}</span>
}

const STATUS: Record<string, [string, string]> = {
  connected: ['good', 'Connected'], healthy: ['good', 'Healthy'], valid: ['good', 'Valid'], completed: ['good', 'Completed'],
  failed: ['bad', 'Failed'], invalid: ['bad', 'Invalid'], error: ['bad', 'Error'],
  untested: ['dim', 'Not tested'], cancelled: ['dim', 'Stopped'], queued: ['warn', 'Queued'],
  running: ['info', 'Running'], clarification: ['warn', 'Needs detail'], interrupted: ['warn', 'Interrupted'],
}
export function StatusBadge({ status }: { status: string }) {
  const [tone, label] = STATUS[status] ?? ['dim', status]
  return <Badge tone={tone}><span className="size-1.5 rounded-full bg-current" />{label}</Badge>
}

export function Modal({ title, children, footer, onClose, wide }: { title: string; children: ReactNode; footer?: ReactNode; onClose: () => void; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { ref.current?.showModal() }, [])
  return (
    <dialog ref={ref} aria-label={title} onCancel={(e) => { e.preventDefault(); onClose() }}
      className={`m-auto w-full animate-rise rounded-2xl border border-line bg-panel p-0 text-text shadow-2xl backdrop:bg-black/60 backdrop:backdrop-blur-xs ${wide ? 'max-w-4xl' : 'max-w-xl'}`}>
      <div className="flex max-h-[88dvh] flex-col">
        <header className="flex items-center justify-between border-b border-line px-5 py-3.5">
          <h2 className="text-base font-semibold">{title}</h2>
          <IconButton icon={X} label="Close" onClick={onClose} />
        </header>
        <div className="min-h-0 overflow-y-auto p-5">{children}</div>
        {footer && <footer className="flex flex-wrap justify-end gap-2 border-t border-line px-5 py-3.5">{footer}</footer>}
      </div>
    </dialog>
  )
}

export function Page({ title, description, actions, children }: { title: string; description?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-7xl p-4 sm:p-6 lg:p-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          {description && <p className="mt-1 max-w-2xl text-dim">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </header>
      {children}
    </div>
  )
}

export function Empty({ icon: Icon, title, children, action }: { icon: LucideIcon; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-6 py-14 text-center">
      <div className="mb-4 rounded-2xl border border-line bg-gradient-to-b from-raised to-panel p-4"><Icon className="size-6 text-violet" /></div>
      <h3 className="text-base font-semibold">{title}</h3>
      {children && <div className="mt-1.5 max-w-md text-dim">{children}</div>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

export function Skeleton({ rows = 3, height = 'h-16' }: { rows?: number; height?: string }) {
  return (
    <div className="space-y-3" role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => <div key={i} className={`animate-pulse rounded-xl bg-panel ${height}`} />)}
    </div>
  )
}

export function Notice({ tone = 'warn', children }: { tone?: 'warn' | 'bad' | 'good' | 'info'; children: ReactNode }) {
  return <div className={`rounded-lg px-3.5 py-2.5 break-words ${TONES[tone]}`}>{children}</div>
}

/** Loading, error and empty handling shared by every list and page. */
export function Loaded<T>({ query, children, rows, height }: { query: { data: T | undefined; error: Error | null; refetch: () => unknown }; children: (data: T) => ReactNode; rows?: number; height?: string }) {
  if (query.data !== undefined) return <>{children(query.data)}</>
  if (query.error) {
    return (
      <Notice tone="bad">
        <div className="flex flex-wrap items-center justify-between gap-3">{query.error.message}<Button small onClick={() => query.refetch()}>Try again</Button></div>
      </Notice>
    )
  }
  return <Skeleton rows={rows} height={height} />
}

export function Progress({ value, label }: { value: number; label: string }) {
  return (
    <div role="progressbar" aria-label={label} aria-valuenow={Math.round(value * 100)} className="h-1.5 overflow-hidden rounded-full bg-raised">
      <div className="h-full rounded-full bg-gradient-to-r from-violet to-blue transition-[width]" style={{ width: `${value * 100}%` }} />
    </div>
  )
}
