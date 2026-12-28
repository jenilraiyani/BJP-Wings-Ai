export type DbType = 'mssql' | 'mysql' | 'postgresql' | 'sqlite'
export type ProviderType = 'gemini' | 'openai' | 'ollama' | 'huggingface' | 'custom_pytorch'
export type Split = 'unassigned' | 'train' | 'validation' | 'test'

export interface Project { id: number; name: string; description: string; created_at: string }

export interface ConnectionOptions {
  driver?: string; encrypt?: boolean; trust_server_certificate?: boolean; windows_auth?: boolean
  allow_write_capable_login?: boolean; ssl?: boolean; ssl_ca?: string; sslmode?: string
}
export interface Connection {
  id: number; name: string; db_type: DbType; host: string; port: number | null; database: string; username: string
  has_password: boolean; options: ConnectionOptions; status: string; status_message: string
  last_checked_at: string | null; schema_synced_at: string | null; table_count: number
}
export interface TestResult { ok: boolean; message: string; warning?: string | null }

export interface SchemaColumn {
  name: string; type: string; nullable: boolean; primary_key: boolean; description: string; selected: boolean
}
export interface SchemaTable {
  key: string; schema: string | null; name: string; kind: 'table' | 'view'; description: string; selected: boolean
  columns: SchemaColumn[]; primary_key: string[]
  foreign_keys: { columns: string[]; ref_schema: string | null; ref_table: string; ref_columns: string[] }[]
  unique_constraints: { name: string | null; columns: string[] }[]
  indexes: { name: string | null; columns: string[]; unique: boolean }[]
}
export interface Schema { database: string; db_type: DbType; tables: SchemaTable[]; synced_at: string | null }

export interface Example { question: string; sql: string }
export interface PromptContent {
  system_prompt: string; database_instructions: string; sql_rules: string
  table_descriptions: Record<string, string>; column_descriptions: Record<string, string>
  relationship_instructions: string; business_rules: string; language_instructions: string; examples: Example[]
}
export interface Prompt {
  id: number; connection_id: number; name: string; is_active: boolean; current_version: number; updated_at: string
}
export interface PromptDetail extends Prompt { content: PromptContent }
export interface PromptVersion { version: number; note: string; created_at: string; content: PromptContent }

export interface Model {
  id: number; name: string; provider: ProviderType; model_name: string; endpoint: string; has_api_key: boolean
  temperature: number; max_output_tokens: number; context_length: number
  settings: { top_p?: number; json_mode?: boolean; device?: string }
  is_active: boolean; health: string; health_message: string; last_checked_at: string | null
}
export interface ModelPreset {
  id: string; name: string; provider: ProviderType; model_name: string; size: string; description: string
  temperature: number; max_output_tokens: number; context_length: number
  settings: { top_p?: number; json_mode?: boolean; device?: string }
  installed: boolean; downloaded: boolean
}

export interface ValidationReport {
  valid: boolean; checks: Record<'syntax' | 'single_statement' | 'read_only' | 'schema', boolean>; errors: string[]
  unknown_tables: string[]; unknown_columns: string[]; tables: string[]; columns: string[]; dialect: string
}
export interface Generation {
  status: 'valid' | 'invalid' | 'clarification' | 'error'; understanding: string; sql: string; explanation: string
  clarification: string; error: string; validation: ValidationReport | null; generation_ms: number; attempts: number
}
export interface HistoryEntry extends Generation {
  id: number; connection_id: number | null; connection_name: string; db_type: DbType; model_id: number | null
  model_label: string; prompt_name: string; prompt_version: number | null; question: string
  execution: { ok: boolean; row_count?: number; elapsed_ms?: number; truncated?: boolean; error?: string } | null
  edited: boolean; saved: boolean; created_at: string
}
export interface ExecutionResult {
  columns: string[]; rows: (string | number | boolean | null)[][]; row_count: number; truncated: boolean
  elapsed_ms: number; executed_sql: string
}

export interface Dataset {
  id: number; name: string; db_type: DbType; created_at: string
  stats: {
    total: number; splits: Partial<Record<Split, number>>; duplicates: number; issues: number; gujarati: number
    avg_question_length: number; avg_sql_length: number; sql_features: Record<string, number>
  }
}
export interface DatasetExample { id: number; question: string; sql: string; split: Split; issue: string }

export interface TrainingRun {
  id: number; name: string; dataset_id: number | null; architecture: string; params: Record<string, string | number>
  status: string; error: string; logs: { at: string; message: string }[]
  epochs: { epoch: number; train_loss: number; validation_loss: number; seconds: number; checkpoint: boolean }[]
  metrics: {
    split: string; examples: number; exact_match: number; syntax_validity: number; best_epoch: number
    best_validation_loss: number
  } | null
  checkpoint: string; model_id: number | null; created_at: string
}

export interface EvaluationSummary {
  model_id: number; model: string; examples: number; exact_match: number; execution_accuracy: number | null
  syntax_validity: number; schema_validity: number; unknown_table_rate: number | null; unknown_column_rate: number | null
  avg_ms: number
}
export interface Evaluation {
  id: number; name: string; split: string; with_execution: boolean; status: string; error: string; total: number
  done: number; summary: EvaluationSummary[]; created_at: string
}
export interface EvaluationDetail extends Evaluation {
  results: {
    model_id: number; model: string; question: string; expected: string; generated: string; status: string
    exact: boolean; execution: boolean | null; syntax: boolean; schema: boolean; ms: number; note: string
  }[]
}

export interface Dashboard {
  totals: { connections: number; tables: number; models: number; queries: number; success_rate: number | null }
  statuses: Record<string, number>
  activity: { date: string; valid: number; other: number }[]
  by_model: { model: string; queries: number; avg_ms: number; valid: number }[]
  connections: { id: number; name: string; db_type: DbType; status: string; tables: number }[]
  models: { id: number; name: string; provider: ProviderType; health: string; is_active: boolean }[]
  recent: HistoryEntry[]
}
