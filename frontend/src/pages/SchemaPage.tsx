import { ChevronRight, Download, Eye, KeyRound, Link2, RefreshCw, Search, Table2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { ConnectionSelect, NeedConnection, useConnection } from '@/components/ConnectionPicker'
import { FileButton } from '@/components/FileButton'
import { Badge, Button, Empty, Loaded, Page } from '@/components/ui'
import { useAction, useProjectData } from '@/hooks/useApi'
import { api } from '@/services/api'
import { ago, readJsonFile } from '@/services/format'
import type { Connection, Schema, SchemaTable } from '@/types'

type Change = { table: string; column?: string; description?: string; selected?: boolean }

/** Saves when focus leaves the field, and only if the text changed. */
function DescriptionInput({ value, label, onSave }: { value: string; label: string; onSave: (text: string) => void }) {
  return (
    <input key={value} aria-label={label} className="input" defaultValue={value} maxLength={2000} placeholder="Add a description"
      onBlur={(e) => e.target.value.trim() !== value && onSave(e.target.value)}
      onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()} />
  )
}

function TableDetail({ table, tables, onChange, onOpen }: { table: SchemaTable; tables: SchemaTable[]; onChange: (c: Change[]) => void; onOpen: (key: string) => void }) {
  const incoming = tables.flatMap((t) => t.foreign_keys
    .filter((fk) => fk.ref_table === table.name && fk.ref_schema === table.schema).map((fk) => ({ from: t, fk })))
  const keyOf = (schema: string | null, name: string) => (schema ? `${schema}.${name}` : name)
  const columnsSelected = table.columns.filter((c) => c.selected).length
  return (
    <div className="card min-w-0">
      <div className="space-y-3 border-b border-line p-5">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="font-mono text-base font-semibold break-all">{table.key}</h2>
          <Badge>{table.kind === 'view' ? 'View' : 'Table'}</Badge>
          <span className="text-xs text-dim">{columnsSelected} of {table.columns.length} columns available to AI</span>
        </div>
        <DescriptionInput label={`Description of ${table.key}`} value={table.description} onSave={(description) => onChange([{ table: table.key, description }])} />
      </div>
      <div className="overflow-x-auto">
        <table className="table-base min-w-[640px]">
          <thead><tr>
            <th className="w-10"><input type="checkbox" aria-label="Select all columns" className="size-4 accent-violet" checked={columnsSelected === table.columns.length}
              onChange={(e) => onChange(table.columns.map((c) => ({ table: table.key, column: c.name, selected: e.target.checked })))} /></th>
            <th>Column</th><th>Type</th><th className="w-1/2">Description</th>
          </tr></thead>
          <tbody>
            {table.columns.map((c) => (
              <tr key={c.name} className={c.selected ? '' : 'opacity-50'}>
                <td className="pt-4!"><input type="checkbox" aria-label={`Let AI use ${c.name}`} className="size-4 accent-violet" checked={c.selected} onChange={(e) => onChange([{ table: table.key, column: c.name, selected: e.target.checked }])} /></td>
                <td className="pt-4! font-mono text-[13px]"><span className="flex items-center gap-2">{c.name}
                  {c.primary_key && <KeyRound className="size-3.5 text-warn" aria-label="Primary key" />}
                  {table.foreign_keys.some((f) => f.columns.includes(c.name)) && <Link2 className="size-3.5 text-blue" aria-label="Foreign key" />}</span></td>
                <td className="pt-4! text-xs text-dim">{c.type}{!c.nullable && ', required'}</td>
                <td><DescriptionInput label={`Description of ${c.name}`} value={c.description} onSave={(description) => onChange([{ table: table.key, column: c.name, description }])} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="grid gap-6 border-t border-line p-5 md:grid-cols-2">
        <section>
          <h3 className="mb-2 font-medium">Relationships</h3>
          {table.foreign_keys.length + incoming.length === 0 && <p className="text-dim">No foreign keys are defined.</p>}
          <ul className="space-y-1.5 font-mono text-xs">
            {table.foreign_keys.map((f, i) => <li key={i}>{f.columns.join(', ')} → <button className="text-blue hover:underline" onClick={() => onOpen(keyOf(f.ref_schema, f.ref_table))}>{f.ref_table}</button>({f.ref_columns.join(', ')})</li>)}
            {incoming.map(({ from, fk }, i) => <li key={`in${i}`} className="text-dim">Used by <button className="text-blue hover:underline" onClick={() => onOpen(from.key)}>{from.name}</button>({fk.columns.join(', ')})</li>)}
          </ul>
        </section>
        <section>
          <h3 className="mb-2 font-medium">Indexes and unique constraints</h3>
          {table.indexes.length + table.unique_constraints.length === 0 && <p className="text-dim">None besides the primary key.</p>}
          <ul className="space-y-1.5 font-mono text-xs">
            {table.unique_constraints.map((u, i) => <li key={`u${i}`}>unique ({u.columns.join(', ')})</li>)}
            {table.indexes.map((x, i) => <li key={i} className="text-dim">{x.name} ({x.columns.join(', ')}){x.unique && ' unique'}</li>)}
          </ul>
        </section>
      </div>
    </div>
  )
}

function Explorer({ connection }: { connection: Connection }) {
  const schema = useProjectData<Schema>(connection.schema_synced_at ? `/connections/${connection.id}/schema` : null)
  const [search, setSearch] = useState('')
  const [openKey, setOpenKey] = useState<string | null>(null)
  const [closed, setClosed] = useState<Set<string>>(new Set())
  const annotate = useAction((base, changes: Change[]) => api.patch(`${base}/connections/${connection.id}/schema/annotations`, { changes }))

  const groups = useMemo(() => {
    const map = new Map<string, SchemaTable[]>()
    const text = search.toLowerCase()
    for (const t of schema.data?.tables ?? []) {
      if (text && !t.key.toLowerCase().includes(text) && !t.columns.some((c) => c.name.toLowerCase().includes(text))) continue
      const name = t.schema ?? connection.name
      map.set(name, [...(map.get(name) ?? []), t])
    }
    return [...map]
  }, [schema.data, search, connection.name])

  return (
    <Loaded query={schema} height="h-40">
      {({ tables }) => {
        const current = tables.find((t) => t.key === openKey) ?? tables[0]
        if (!current) return <div className="card"><Empty icon={Table2} title="No tables found">The login may not have permission to see any tables in this database.</Empty></div>
        return (
          <div className="grid items-start gap-5 lg:grid-cols-[300px_1fr]">
            <div className="card flex max-h-[45dvh] flex-col lg:sticky lg:top-6 lg:max-h-[calc(100dvh-10rem)]">
              <div className="relative border-b border-line p-3">
                <Search className="absolute top-5.5 left-6 size-4 text-dim" />
                <input className="input pl-9" aria-label="Search tables and columns" placeholder="Search tables, columns" value={search} onChange={(e) => setSearch(e.target.value)} />
              </div>
              <div className="overflow-y-auto p-2">
                {groups.map(([name, items]) => (
                  <div key={name}>
                    <div className="flex items-center gap-1 pr-2">
                      <button className="flex flex-1 items-center gap-1.5 px-1 py-1.5 text-left font-medium" aria-expanded={!closed.has(name)}
                        onClick={() => { const next = new Set(closed); if (!next.delete(name)) next.add(name); setClosed(next) }}>
                        <ChevronRight className={`size-4 text-dim transition-transform ${closed.has(name) ? '' : 'rotate-90'}`} />{name}<span className="text-xs font-normal text-dim">{items.length}</span>
                      </button>
                      <button className="text-xs text-blue hover:underline" onClick={() => { const on = !items.every((t) => t.selected); annotate.mutate(items.map((t) => ({ table: t.key, selected: on }))) }}>
                        {items.every((t) => t.selected) ? 'Clear' : 'Select all'}
                      </button>
                    </div>
                    {!closed.has(name) && items.map((t) => (
                      <div key={t.key} className={`flex items-center gap-2.5 rounded-lg pl-3 ${t.key === current.key ? 'bg-violet/15' : 'hover:bg-raised'}`}>
                        <input type="checkbox" aria-label={`Let AI use ${t.key}`} checked={t.selected} className="size-4 accent-violet" onChange={(e) => annotate.mutate([{ table: t.key, selected: e.target.checked }])} />
                        <button className={`flex min-w-0 flex-1 items-center gap-2 py-2 pr-2 text-left ${t.selected ? '' : 'text-dim line-through'}`} onClick={() => setOpenKey(t.key)}>
                          {t.kind === 'view' ? <Eye className="size-4 shrink-0 text-blue" /> : <Table2 className="size-4 shrink-0 text-violet" />}
                          <span className="truncate font-mono text-[13px]">{t.name}</span>
                        </button>
                      </div>
                    ))}
                  </div>
                ))}
                {groups.length === 0 && <p className="p-4 text-center text-dim">Nothing matches "{search}".</p>}
              </div>
            </div>
            <TableDetail key={current.key} table={current} tables={tables} onChange={(c) => annotate.mutate(c)} onOpen={setOpenKey} />
          </div>
        )
      }}
    </Loaded>
  )
}

export function SchemaPage() {
  const { query, connection, select } = useConnection()
  const refresh = useAction((base, id: number) => api.post<Schema>(`${base}/connections/${id}/schema/refresh`), { success: (s) => `Schema refreshed: ${s.tables.length} tables` })
  const importFile = useAction(async (base, input: { id: number; file: File }) =>
    api.post<Schema>(`${base}/connections/${input.id}/schema/import`, await readJsonFile(input.file)), { success: 'Schema imported from file' })
  const exportFile = useAction((base, c: Connection) => api.download(`${base}/connections/${c.id}/schema/export`, `${c.name}-schema.json`))

  return (
    <Page title="Schema explorer" description="Choose what the AI may use and describe what it means. Only names and types are read, never your data."
      actions={connection && <>
        <ConnectionSelect connections={query.data!} value={connection.id} onChange={select} />
        <FileButton label="Import" accept=".json" busy={importFile.isPending} onFile={(file) => importFile.mutate({ id: connection.id, file })} />
        <Button icon={Download} disabled={!connection.schema_synced_at} onClick={() => exportFile.mutate(connection)}>Export</Button>
        <Button variant="primary" icon={RefreshCw} busy={refresh.isPending} onClick={() => refresh.mutate(connection.id)}>Refresh</Button>
      </>}>
      <Loaded query={query}>
        {() => !connection
          ? <div className="card"><NeedConnection /></div>
          : connection.schema_synced_at
            ? <><p className="mb-3 text-xs text-dim">Imported {ago(connection.schema_synced_at)}</p><Explorer key={connection.id} connection={connection} /></>
            : <div className="card"><Empty icon={Table2} title="Schema not imported yet" action={<Button variant="primary" icon={RefreshCw} busy={refresh.isPending} onClick={() => refresh.mutate(connection.id)}>Import schema</Button>}>Read the tables, columns and relationships from {connection.name}.</Empty></div>}
      </Loaded>
    </Page>
  )
}
