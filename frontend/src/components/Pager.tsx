import { Button } from './ui'

export function Pager({ total, offset, size, onChange }: { total: number; offset: number; size: number; onChange: (offset: number) => void }) {
  if (total <= size) return null
  return (
    <div className="flex items-center justify-between border-t border-line px-4 py-3">
      <span className="text-xs text-dim">{offset + 1} to {Math.min(offset + size, total)} of {total}</span>
      <div className="flex gap-2">
        <Button small disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - size))}>Previous</Button>
        <Button small disabled={offset + size >= total} onClick={() => onChange(offset + size)}>Next</Button>
      </div>
    </div>
  )
}
