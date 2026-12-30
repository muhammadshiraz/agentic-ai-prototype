# Agentic AI Prototype

![How the demo works: a React chat page talks to FastAPI, which uses document search, private sessions and a language model with two tools](./screenshots/agentic-ai-cover.png)

A chat agent that answers questions about [my published projects](https://github.com/muhammadshiraz) from the documents themselves, shows the passages it used, and refuses when the answer isn't there.

FastAPI on the backend, React on the frontend, and either Groq or OpenAI for the model.

> **Status:** prototype. An earlier version of this README claimed Pinecone RAG, MCP servers and real-world tools. The code did not do those things: retrieval returned a fixed sentence and "memory" was one dictionary shared by every visitor. This version replaces them with parts that work and tests that check them.

## What happens when you ask something

1. The browser opens a private session and gets a random token. The server stores only a hash of it.
2. The model decides which tool to call: `search_knowledge` or `save_note`. If the first search misses, it can search again with other words. Each question gets at most four model calls.
3. `search_knowledge` ranks 115 passages taken from six public READMEs and returns the best six. A short synonym list in `retrieval.py` lets "job" find "role".
4. The model replies with a small JSON object that includes the ids of the passages it relied on.
5. The server checks those ids against what was actually retrieved in that turn. **An answer with no real source is replaced by a refusal**, whatever the model wrote.
6. Questions about the visitor ("What am I hiring for?") are answered from their own notes and messages, never from the documents. If they have said nothing yet, the server replies that it hasn't been told.

### When the AI is unavailable

With no API key, no credit, an outage at the AI service or a request limit reached, chat switches to search-only mode. It shows the passages that best match the words in the question, labelled "Search results, not an AI answer". It writes no answer, makes no further calls to the AI service, and does not judge whether a passage answers the question.

The check in step 5 proves the cited passage exists. It cannot prove the model read it correctly, which is what the live evals are for.

## Evals

`backend/evals/cases.json` holds 45 questions: 30 that the documents answer, 10 that must be refused and 5 about the visitor.

| Eval | Needs a key | Result |
|---|---|---|
| Retrieval, main questions: the right passage is in the top 6 | No, runs in CI | **30 of 30**, MRR 0.75 (BM25 only) |
| Retrieval, 20 check questions in new wording | No, runs in CI | **13 of 20**, MRR 0.47 (BM25 only) |
| Live, 30 answerable questions: the reply cites a right source | Yes | **28 of 30** |
| Live, 10 questions with no answer: the reply refuses | Yes | **7 of 10**, 10 of 10 after a fix |
| Live, 5 questions about the visitor, with and without saved notes | Yes | **4 of 5**, 5 of 5 after a fix |

**Expect new questions to do worse than 30 of 30.** The synonym list was tuned on the main questions. The 20 in `evals/check.json` were written before that tuning and were not used for it, so 13 of 20 is the fairer number. They went from 11 to 13 because search now returns six passages instead of four; the synonyms added nothing on these. Most of the remaining misses are plain search failures on questions such as "Where is he based?".

These scores search with the visitor's exact words. In the app the model writes the search itself, is shown the documents' section names, and can search twice. The live evals measure that.

The live results are one complete run of all 45 questions with `openai/gpt-oss-120b` on Groq and BM25 search, finished on 30 December 2026 over more than one day because of the free plan's daily limit. It took 91 model requests and 107,537 tokens. The six failures:

- **Two answerable questions.** "What did his published paper study?" was answered from the CLIP project, which is not the published paper. "How can a user share their crypto portfolio without revealing balances?" was refused although the documents answer it. Neither is fixed.
- **Three off-topic questions**, such as the capital of Australia. The app gave no false answer, but it said "You haven't told me that in this session" instead of refusing.
- **One question about the visitor.** With no notes saved, "What am I hiring for?" was answered from the profile in the documents.

The prompt was then changed for the last four, and only those two groups were rerun: 10 of 10 and 5 of 5. The 30 answerable questions have not been rerun with the new prompt.

Read all of this with care:

- **It is not a test on unseen questions.** Search and the prompt were improved after earlier runs on these same questions, and the last fix was made for failures listed here. The 20 check questions have not been run live.
- **Results move between runs.** An earlier version scored 30 of 30 and 10 of 10 on 28 December 2026.
- **A right source does not mean every sentence is right.** In that earlier run an AI assistant also compared the 30 answers with their cited passages. Two contained a claim the source does not support. The latest answers have not had that check.

The answer key has been corrected three times where a passage that does answer a question was not listed, most recently for the question about sharing a portfolio without revealing balances.

```bash
cd backend
python evals/run.py          # retrieval, free
python evals/run.py --live   # all 45 questions through the model, about 25 minutes on Groq's free plan
```

## Run it

You need Python 3.11 or newer, and Node 20 or newer. For AI answers you also need a key from [Groq](https://console.groq.com) (free plan available) or OpenAI (paid). Without one, chat runs in search-only mode.

```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env            # add GROQ_API_KEY or OPENAI_API_KEY for AI answers
python app.py
```

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173. API docs are at http://localhost:8000/docs. `docker compose up` starts both.

Run the tests, which never contact an AI service:

```bash
cd backend
python -m pytest
```

They run on SQLite. Set `TEST_DATABASE_URL` to a Postgres server to run them on Postgres too, as CI does. Each Postgres test creates its own schema and drops it afterwards.

### Groq or OpenAI

If `GROQ_API_KEY` is set, the app uses Groq with `openai/gpt-oss-120b`. Otherwise it uses `OPENAI_API_KEY`. Set `GROQ_MODEL` or `OPENAI_MODEL` to change the model.

In December 2026 Groq's free plan allowed 100 requests a day for this model. A question normally takes two, so expect about 50 AI answers a day across all visitors, then search-only mode.

### Optional: embeddings (OpenAI only)

```bash
cd backend
python scripts/build_index.py
```

This writes `knowledge_index.json`, and search then combines embeddings with BM25. If the documents change and the index doesn't, the app ignores the index and logs a warning. This path is tested with made-up vectors only, so run the evals before and after to see whether it helps.

To refresh the documents from GitHub: `python scripts/sync_knowledge.py`.

## API

Every route except the first two needs `Authorization: Bearer <token>`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Health, retrieval mode, passage count |
| POST | `/api/session` | Start a session and get a token |
| GET | `/api/session` | Your notes and per-question measurements |
| DELETE | `/api/session` | Delete the session and everything in it |
| POST | `/api/chat` | Ask a question |

## Limits and privacy

- 10 messages a minute per session, 20 new sessions an hour per address, 500 model calls a day in total. All are set in `.env`.
- Sessions end after two hours without use. Their data is erased the next time anyone starts a session. A hosted database can keep deleted rows in its restore history for longer: on Neon's free plan, up to six hours.
- Measurements record time, tokens and tool names, never message text.
- When AI answers are on, messages are sent to Groq or OpenAI to produce the reply. On Groq, turn on Zero Data Retention in the console's Data Controls.

## Before deploying

- **Storage.** Set `DATABASE_URL` to a Postgres database, such as one on Neon's free plan. The tables are created on first use. Without it, sessions and limits live in a SQLite file. That suits a single server, but on Vercel each instance would keep its own copy in `/tmp` and lose it on restart. `GET /` reports which storage is in use.
- **Spending.** If you use a paid account, set a hard budget with the provider as well. The daily cap here is a second line of defence.
- **Order.** The new frontend and backend must be released together, because the API changed.
- **CORS.** Set `ALLOWED_ORIGINS` to your frontend's address.
- Set `VITE_API_URL` when building the frontend if the backend is not at the default address. Never put a secret in a `VITE_` variable.

## Layout

```
backend/
  app.py            routes, limits, errors
  agent.py          tool loop and citation check
  providers.py      Groq and OpenAI connections
  retrieval.py      passages, BM25, optional embeddings
  store.py          sessions, notes, measurements, rate limits (SQLite or Postgres)
  knowledge/        the documents it answers from
  evals/            45 questions and the runner
  tests/
frontend/src/
```

## Author

Muhammad Shiraz · [GitHub](https://github.com/muhammadshiraz) · [LinkedIn](https://www.linkedin.com/in/muhammadshiraz/) · muhammadshiraz996@gmail.com

Rebuilt with help from Claude.
