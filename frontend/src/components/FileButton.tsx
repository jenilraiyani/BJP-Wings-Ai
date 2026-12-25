import { Upload } from 'lucide-react'
import { useRef } from 'react'
import { Button } from './ui'

export function FileButton({ label, accept, busy, onFile }: { label: string; accept: string; busy?: boolean; onFile: (file: File) => void }) {
  const input = useRef<HTMLInputElement>(null)
  return (
    <>
      <Button icon={Upload} busy={busy} onClick={() => input.current?.click()}>{label}</Button>
      <input ref={input} type="file" accept={accept} hidden onChange={(e) => {
        const file = e.target.files?.[0]
        e.target.value = '' // lets the same file be chosen again
        if (file) onFile(file)
      }} />
    </>
  )
}
