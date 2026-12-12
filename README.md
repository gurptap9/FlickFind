# FlickFind (upgraded) — free AI movie & TV recommender

Everything here runs on **free** services:

| Part | Free service |
|---|---|
| Movie/TV data | TMDB API (you already have a token) |
| AI agent ("Ask AI") | Groq free tier (any OpenAI-compatible provider also works) |
| Website hosting | Render free web service |
| Database (accounts, lists) | Neon free Postgres (Render's free disk is wiped on restart) |

Free tiers change, so check each provider's current limits when you sign up.

---

## What's new

- **Ask AI tab** (in the ✦ FlickFind AI popup): type things like *"feel-good Hindi comedy"* or *"a mind-bending series like Dark"*. The AI turns it into a search plan, FlickFind fetches **real** titles from TMDB, then the AI picks the best ones and explains why. It can only choose from titles TMDB returned, so it can't invent movies.
- **Personal picks**: your Watched list is hidden from results, and your Watched/Wishlist titles guide the AI.
- **Still works if the AI is down or out of free quota** (falls back to normal ranking).
- **Much faster**: keyword lookups now run in parallel, TMDB answers are cached.
- **Bug fix**: the genre boxes now actually influence results (they were compared by id vs. name before).
- **Light enough for free hosting**: PyTorch / sentence-transformers is now optional (it needs ~1 GB; free hosts have ~512 MB).
- **Safer**: secrets only from environment variables, `DEBUG` off on the server, Postgres support, TMDB/JustWatch attribution in the footer.

---

## Part 1 — Get your free keys (10 minutes)

1. **TMDB token** — themoviedb.org → Settings → API → copy the long **"API Read Access Token"**.
   **Important:** your old token was inside the zip you shared, so create a **new** one and stop using the old.
2. **Groq key** — sign up at console.groq.com (no credit card), open **API Keys**, create a key (starts with `gsk_`).
3. **Neon database** — sign up at neon.tech, create a project, copy the **connection string** (starts with `postgresql://`).

Keep these private. Never paste them into GitHub files or chats.

---

## Part 2 — (Optional) Try it on your computer first

Needs Python 3.12 or newer.

```bash
cd flickfind
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then open .env and fill in the keys
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000. Run the self-checks any time with `python manage.py test`.

Want your original local PyTorch model back (on your own computer only)?
`pip install -r requirements-local-ai.txt` and add `USE_LOCAL_EMBEDDINGS=1` to `.env`.

---

## Part 3 — Put it online for free

### A. Upload the project to GitHub
1. Create a free account at github.com → **New repository** → name it `flickfind` (Private is fine).
2. Click **uploading an existing file** and drag in everything from this folder.
3. Make sure `render.yaml`, `requirements.txt`, `build.sh` and `manage.py` are at the **top level** of the repo (not inside another folder).
4. Do **not** upload `.env`, `.venv`, or `db.sqlite3` (this zip doesn't contain them).

### B. Deploy on Render
1. Sign up at render.com (log in with GitHub).
2. **New → Blueprint** → choose your `flickfind` repo. Render reads `render.yaml` and sets everything up.
3. When asked, paste:
   - `TMDB_API_TOKEN` → your new TMDB token
   - `LLM_API_KEY` → your Groq key
   - `DATABASE_URL` → your Neon connection string
4. Click **Apply** and wait for the build (a few minutes). Your site appears at `https://flickfind-xxxx.onrender.com`.

### C. What to expect on the free plan
- The site **sleeps after ~15 minutes without visitors** and takes roughly a minute to wake on the next visit.
- Groq has daily/minute limits. FlickFind limits each visitor to ~20 AI requests/hour and ~400/hour in total so the free quota lasts. When it runs out, the site keeps working with standard ranking and says so.
- TMDB's free API is meant for non-commercial projects; check their terms before earning money from the site.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| Build fails about the Python version | In Render → Environment, change `PYTHON_VERSION` to a version Render supports (3.12 or newer). |
| "Disallowed host" / 400 error | Add an environment variable `ALLOWED_HOSTS` = your site's address (e.g. `myapp.com`). `*.onrender.com` is already allowed. |
| "CSRF verification failed" on login | Add `CSRF_TRUSTED_ORIGINS` = `https://your-site-address`. |
| Ask AI says "AI is resting" | Quota/limit hit, wrong `LLM_API_KEY`, or a model was retired. Open Render → Logs and look for lines starting `LLM`. Set `LLM_MODEL` to a model currently listed in the Groq console. |
| Database errors | Re-copy `DATABASE_URL` from Neon (it must include `?sslmode=require`). |
| Homepage empty | `TMDB_API_TOKEN` is wrong or missing. |

## Using a different free AI provider
No code changes needed. Set `LLM_API_KEY`, `LLM_BASE_URL` and `LLM_MODEL` to any OpenAI-compatible provider's values.

## File map
- `movies/agent.py` — the Ask AI pipeline (plan → retrieve → rank → AI pick → validate)
- `movies/llm.py` — provider-agnostic free-LLM client with model fallback + caching
- `movies/recommendations.py` — scoring engine (fixed + lighter)
- `movies/tmdb.py` — cached TMDB client
- `movies/helpers.py` — parallel fetching, taste profile, rate limits
- `render.yaml`, `build.sh`, `requirements.txt` — deployment
