import { useMemo } from 'react'

const TOKEN = /(--[^\n]*|\/\*[\s\S]*?\*\/)|('(?:''|[^'])*')|\b(\d+(?:\.\d+)?)\b|([A-Za-z_][\w$]*)/g
const KEYWORDS = new Set(('select from where and or not in is null like between exists case when then else end as on join inner left right full outer ' +
  'cross apply group by order having distinct top limit offset fetch next rows only union all intersect except with recursive over partition asc desc cast').split(' '))

function highlight(sql: string) {
  const parts = []
  let last = 0
  for (const match of sql.matchAll(TOKEN)) {
    const [text, comment, string, number, word] = match
    let style = ''
    if (comment) style = 'sql-comment'
    else if (string) style = 'sql-string'
    else if (number) style = 'sql-number'
    else if (word && KEYWORDS.has(word.toLowerCase())) style = 'sql-keyword'
    else if (word && /^\s*\(/.test(sql.slice(match.index + text.length))) style = 'sql-function'
    if (!style) continue
    parts.push(sql.slice(last, match.index), <span key={match.index} className={style}>{text}</span>)
    last = match.index + text.length
  }
  parts.push(sql.slice(last))
  return parts
}

const TEXT = 'font-mono text-[13px] leading-6 whitespace-pre-wrap [overflow-wrap:anywhere]'

export function SqlView({ sql, className = '' }: { sql: string; className?: string }) {
  const content = useMemo(() => highlight(sql), [sql])
  return <pre className={`${TEXT} ${className}`}>{content}</pre>
}

/** A textarea laid over highlighted text, so both always have the same size. */
export function SqlEditor({ value, onChange, label, id, minHeight = '7rem' }: { value: string; onChange: (sql: string) => void; label?: string; id?: string; minHeight?: string }) {
  return (
    <div className="grid rounded-lg border border-line bg-ink transition-colors focus-within:border-violet" style={{ minHeight }}>
      <SqlView sql={`${value}\n`} className="pointer-events-none col-start-1 row-start-1 p-3" />
      <textarea id={id} aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} spellCheck={false}
        className={`${TEXT} col-start-1 row-start-1 resize-none overflow-hidden bg-transparent p-3 text-transparent caret-white outline-none selection:bg-violet/40`} />
    </div>
  )
}
