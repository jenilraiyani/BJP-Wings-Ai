# QueryCraft AI

Ask SQL Server, MySQL, PostgreSQL and SQLite databases questions in English or Gujarati. QueryCraft writes the SQL, checks it, and runs it only after you confirm.

## Requirements

- Windows 10 or 11
- Python 3.12 or newer, with the `py` launcher (developed and tested on 3.15)
- Node.js 22 or newer
- For SQL Server: Microsoft ODBC Driver 17 or 18
- For local models: enough free RAM to hold the model. A GPU is optional.

## Install and start

```bat
setup.bat
start.bat
```

`setup.bat` installs everything, creates `backend\.env` with a new encryption key, creates a sample database and builds the frontend. Use `setup.bat --no-ml` to skip PyTorch if you only use Gemini, an OpenAI-compatible server or Ollama.

`start.bat` serves the app at http://127.0.0.1:8000. The Swagger API documentation is at http://127.0.0.1:8000/docs.

### Development mode

```bat
cd backend
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000

cd frontend
npm run dev
```

Open http://localhost:5173. Vite forwards `/api` to port 8000.

## First steps

1. Create a project.
2. In **Connections**, add a database. To try the sample, choose SQLite and enter the full path to `samples\voters_sample.db`.
3. In **Schema explorer**, clear any table or column the AI must not use, and describe unclear names.
4. In **Model manager**, add a model, test it and activate it.
5. In **Prompt studio**, create a prompt with your business rules and examples.
6. Ask questions in **Query Studio**.

## Configuration

Settings live in `backend\.env`. Every option is listed in `backend\.env.example`.

Back up `QUERYCRAFT_ENCRYPTION_KEY`. Without it, stored passwords and API keys cannot be read and must be entered again.

## Database setup

Create a login that can only read. For SQL Server:

```sql
CREATE LOGIN querycraft_reader WITH PASSWORD = '<strong password>';
USE YourDatabase;
CREATE USER querycraft_reader FOR LOGIN querycraft_reader;
ALTER ROLE db_datareader ADD MEMBER querycraft_reader;
```

For PostgreSQL, grant `CONNECT`, `USAGE` on the schema and `SELECT` on its tables. For MySQL, grant `SELECT` on the database.

For a local SQL Server, leave the port empty and turn on "Trust the server certificate".

QueryCraft's own data is in `backend\data\querycraft.db`. Migrations run at startup. After changing `app\database\models.py`:

```bat
cd backend
.venv\Scripts\python -m alembic revision --autogenerate -m "describe the change"
```

## How queries are kept safe

| Layer | What it does |
| --- | --- |
| Parser | SQLGlot must parse exactly one `SELECT` in the database's dialect. Statements that write, and risky functions such as `xp_cmdshell` or `pg_read_file`, are refused. |
| Schema check | Every table and column must exist in the imported schema and be selected. |
| Confirmation | Generating never runs SQL. Running needs a click and a second confirmation. |
| Database session | SQLite opens read-only. PostgreSQL and MySQL use read-only transactions. SQL Server has no such mode, so a login with database-wide write permission is blocked unless you allow it for that connection. |
| Limits | 30 second timeout and 500 rows by default. |

Hosted models receive your question, prompt, examples and table and column names. They never receive rows. Query results are not saved; history keeps only the row count and time.

**There is no login.** The app listens only on this computer. Do not expose it to a network without adding authentication.

## Training your own model

Upload a CSV or JSON file with `question` and `sql` columns in **Datasets**, split it, then use **Training**. `samples\voters_dataset.json` is an example. Training needs at least 20 usable training pairs.

- **GRU with attention** trains from scratch and works on a CPU. It is a baseline that learns only the patterns and values in your data.
- **Fine-tune a Hugging Face model** starts from an encoder-decoder. Use a multilingual one, such as `google/mt5-small`, for Gujarati. The original T5 models have no `<` token, which SQL often needs.

To add another architecture, implement `loss`, `predict` and `save` as in `backend\app\ai\seq2seq.py`. To add a model provider, implement `Provider` and register it in `backend\app\ai\model_registry.py`.

## Tests

```bat
cd backend
.venv\Scripts\python -m pytest

cd frontend
npm run typecheck
```

To include the SQL Server tests, set `QUERYCRAFT_TEST_MSSQL_HOST=localhost`. They use Windows authentication and create and drop their own tables in `tempdb`.

## Project structure

```
backend/
  app/
    main.py            application, error handling, serves the built frontend
    core/              settings, encryption, errors
    api/routes/        REST endpoints
    services/          connections, schema, prompts, NL2SQL, validation, datasets, training, evaluation
    ai/                providers, model registry, answer parsing, trainable models
    database/          SQLAlchemy models and session
  migrations/          Alembic migrations
  scripts/             .env and sample data creation
  tests/
frontend/src/
  pages/  components/  layouts/  contexts/  hooks/  services/  types/
samples/               sample database and training dataset (invented people)
```

## Known limits

- "Valid" means the SQL is safe and fits the schema. It does not prove that the SQL answers the question.
- Models trained here see only the question, not the schema or prompt, so each suits one database.
- One training run and one evaluation run at a time. A server restart marks active runs as interrupted.
- The SQL Server permission check covers database-wide rights, not write access granted on single tables.
