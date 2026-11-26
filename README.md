# rag-earthquake-project

GempaBot is an earthquake data chat application. The frontend uses Next.js and the API uses FastAPI, Groq, and PostgreSQL on Supabase.

## Run locally on Windows

### Requirements

- Python 3.11 or later
- Node.js LTS (includes npm)
- A Supabase PostgreSQL connection string
- A Groq API key

### 1. Configure the backend

Create `backend/.env` and add your own credentials. Do not commit this file.

```env
DATABASE_URL=postgresql://USER:PASSWORD@HOST:PORT/DATABASE
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-20b
```

`DATABASE_URL` must be the PostgreSQL connection string from Supabase, not the Supabase project URL or anon key. The database must have the tables and earthquake records required by the app.

### 2. Start the backend

Open PowerShell in the project folder and run:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn main:app --reload --port 8000
```

Keep this terminal open. Check that the API is responding at <http://localhost:8000/health>.

If you already have an admin account, skip this. To create one once, open another PowerShell terminal in `backend`, activate the virtual environment, and run:

```powershell
python create_admin.py --username admin --password "choose-a-password" --role admin
```

### 3. Start the frontend

Open a second PowerShell terminal in the project folder and run:

```powershell
cd frontend
npm ci
npm run dev
```

If PowerShell reports that `npm` is not recognized after Node.js was installed, close and reopen the terminal. If it reports that scripts are disabled, use `npm.cmd ci` and `npm.cmd run dev` instead.

### 4. Open GempaBot

Go to <http://localhost:3000/login> and sign in. Keep both backend and frontend terminals running while using the app.

## First-time Supabase setup

If the tables have not been created yet, run `backend/setup_db.sql` and then `backend/auth_setup.sql` in the Supabase SQL Editor. Add earthquake data to the `earthquakes` table; the local CSV files are not imported automatically.
