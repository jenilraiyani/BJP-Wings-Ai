import { CircleAlert, CircleCheck, X } from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Button, Modal } from '@/components/ui'

interface ConfirmOptions { title: string; body: ReactNode; action: string; danger?: boolean }
interface Feedback {
  toast: (message: string, kind?: 'good' | 'bad') => void
  confirm: (options: ConfirmOptions) => Promise<boolean>
}

const Context = createContext<Feedback | null>(null)

export function useFeedback() {
  const value = useContext(Context)
  if (!value) throw new Error('useFeedback needs FeedbackProvider')
  return value
}

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<{ id: number; message: string; kind: 'good' | 'bad' }[]>([])
  const [dialog, setDialog] = useState<ConfirmOptions | null>(null)
  const resolver = useRef<(ok: boolean) => void>(undefined)
  const nextId = useRef(0)
  const stack = useRef<HTMLDivElement>(null)

  const dismiss = (id: number) => setToasts((list) => list.filter((t) => t.id !== id))
  const toast = useCallback((message: string, kind: 'good' | 'bad' = 'good') => {
    const id = ++nextId.current
    setToasts((list) => [...list.slice(-3), { id, message, kind }])
    setTimeout(() => dismiss(id), kind === 'bad' ? 9000 : 4000)
  }, [])
  const confirm = useCallback((options: ConfirmOptions) => {
    setDialog(options)
    return new Promise<boolean>((resolve) => { resolver.current = resolve })
  }, [])
  const close = (ok: boolean) => {
    setDialog(null)
    resolver.current?.(ok)
  }
  // Re-opening the popover lifts messages above any dialog opened since.
  useEffect(() => {
    const element = stack.current
    if (!element) return
    if (element.matches(':popover-open')) element.hidePopover()
    if (toasts.length) element.showPopover()
  }, [toasts])
  const value = useMemo(() => ({ toast, confirm }), [toast, confirm])

  return (
    <Context.Provider value={value}>
      {children}
      {dialog && (
        <Modal title={dialog.title} onClose={() => close(false)}
          footer={<>
            <Button onClick={() => close(false)}>Cancel</Button>
            <Button variant={dialog.danger ? 'danger' : 'primary'} onClick={() => close(true)}>{dialog.action}</Button>
          </>}>
          <div className="text-dim">{dialog.body}</div>
        </Modal>
      )}
      <div ref={stack} popover="manual" aria-live="polite" className="inset-auto right-4 bottom-4 m-0 w-96 max-w-[calc(100vw-2rem)] space-y-2 bg-transparent p-0 text-text">
        {toasts.map((t) => (
          <div key={t.id} className="flex animate-rise items-start gap-3 rounded-lg border border-line bg-raised p-3 shadow-xl shadow-black/40">
            {t.kind === 'good'
              ? <CircleCheck className="mt-0.5 size-4 shrink-0 text-good" />
              : <CircleAlert className="mt-0.5 size-4 shrink-0 text-bad" />}
            <p className="min-w-0 flex-1 break-words">{t.message}</p>
            <button onClick={() => dismiss(t.id)} aria-label="Dismiss" className="text-dim hover:text-text"><X className="size-4" /></button>
          </div>
        ))}
      </div>
    </Context.Provider>
  )
}
