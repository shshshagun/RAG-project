# ResolveAI

[![Tests](https://github.com/shshshagun/ResolveAI/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/shshshagun/ResolveAI/actions/workflows/tests.yml)

**Try it live: [resolveai-store.streamlit.app](https://resolveai-store.streamlit.app)**. Choose **Sign in**, then a demo customer, to shop, cancel an order or ask for a refund without an account. If the app is asleep, press the button to wake it and wait a minute.

An AI support assistant for a made-up online store. It answers policy questions from the store's documents, looks up orders, fills a cart, takes mock orders in Razorpay test mode, and handles refunds: a new, unshipped order is refunded at once, and anything else waits for a person to approve it.

All products, customers and orders are made up. Payments use **test mode only**, so no real money moves.

## What it can do

- **Chat:** answers with sources, shows each step it took, and says "I don't know" when the documents don't have the answer
- **Shopping in the chat:** finds and compares products, fills the cart, repeats an old order and shows the payment button
- **Languages:** English, Hindi and Hinglish. Questions are searched in English, because the documents are in English
- **Ratings:** a thumbs up or down on each answer, listed on the Team page
- **Shop:** product filters, a cart and mock orders
- **Sign-in:** a Google account, or a demo customer to try it without one
- **Your orders:** order progress, test payment, refund requests and refund receipts
- **Results:** the score on the evaluation questions, with every answer, including the wrong ones
- **Team:** a password-protected page to mark orders as shipped, and to approve or reject refunds

## How it works

```mermaid
flowchart TD
    U[Customer message] --> G{Safety checks}
    G -->|blocked| B[Fixed reply]
    G --> R[Router]
    R -->|policy| P[Researcher] --> C[(ChromaDB)]
    R -->|shop| K[Shop agent] --> L[Cart, then the customer places the order]
    R -->|order| O[Order agent] --> T[Order and payment tools]
    R -->|refund| F[Refund agent] --> D{Unshipped and under 12 hours old?}
    R -->|other| H[Fixed reply]
    T --> S[(Postgres or SQLite)]
    T --> Z[Razorpay test mode]
    D -->|yes| X
    D -->|no| A{A person approves?}
    A -->|yes| X[Send refund] --> Z
    A -->|no| N[Rejected]
```

| Concept | Where |
|---|---|
| Embeddings | `knowledge.py` splits the documents and embeds each chunk |
| Vector database | `search.py` stores the chunks in ChromaDB and finds the closest ones |
| RAG | `assistant.py` answers only from the chunks that were found |
| Agent orchestration and memory | `graph.py` routes messages with LangGraph and remembers the conversation |
| Tool calling | `agent.py` runs the tools in `tools.py` that the model asks for |
| Human in the loop | `approval.py` pauses a refund until a person decides, unless the order is new and unshipped |
| Guardrails | `guardrails.py` checks every message before the model sees it |
| Evaluation | `evaluate.py` scores the assistant on 30 questions |

**Built with:** Python 3.11, Gemini API, ChromaDB, LangChain text splitters, LangGraph, Postgres, SQLite, Razorpay, Streamlit, pytest and GitHub Actions.

## Safety rules

- Only `rzp_test_` keys are accepted. The app stops if it finds a live key.
- Amounts always come from the database, never from the model or the customer.
- The model can only ask for a refund. Plain code decides whether it is sent at once (paid, not shipped, placed at most 12 hours ago, first request) or needs a person.
- An order cannot be shipped and refunded at the same moment, because both lock it first.
- Refund receipts are built from the database, not written by the model.
- The database allows one refund per order, and retries cannot refund twice.
- The shop agent can only change a copy of the visitor's own cart, up to 5 of each product. It has no tool that sets a price or places an order: the customer presses **Place order**.
- Customers see only their own orders. The email comes from the sign-in, never from the model or the message.
- Card numbers and attempts to change the assistant's rules are stopped before they reach the model.

## Run it

You need Python 3.11 and a free Gemini API key from Google AI Studio. For payments, you also need free Razorpay **test** keys.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Fill in `.env`, then start the app:

```powershell
streamlit run app.py
```

| Setting | Needed for |
|---|---|
| `GEMINI_API_KEY` | Chat |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` | Test payments and their refunds |
| `TEAM_PASSWORD` | The Team page |
| `APP_URL` | Returning to the app after a payment. Use your live link when the app is online |
| `DATABASE_URL` | Optional. A Postgres address, used for the live app. Without it, the app uses a local SQLite file |
| `GEMINI_MODEL` | Optional. Default: `gemini-3.5-flash-lite` |
| `MAX_DISTANCE` | Optional. How close a document must be to count. Default: `0.5` |

**Google sign-in (optional).** Without it, visitors can still use the demo customers.

1. In [Google Cloud Console](https://console.cloud.google.com/auth/overview), set up the consent screen with the audience **External**. Then create an OAuth client of the type **Web application**.
2. Add `http://localhost:8501/oauth2callback` as an authorized redirect URI. Add the same address with your live link when the app is online.
3. Copy only the `[auth]` part of `.streamlit/secrets.toml.example` into `.streamlit/secrets.toml`. Fill in the client ID, the client secret, the local redirect address and a long random `cookie_secret`.

Pages that miss a setting explain what to add. The rest of the app keeps working.

## Test it

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

The tests use stand-ins for Gemini and Razorpay, so they need no keys. To run them on Postgres too, set `TEST_DATABASE_URL` to an **empty test database**, because the tests delete everything in it.

GitHub runs more than 190 tests on both databases for every pull request. They cover the refund rules, payments, sign-in, privacy between customers and every page.

## Evaluation

```powershell
python evaluate.py
```

This asks the real assistant 30 questions and checks the route, the source, the tools used and the answer. It takes several minutes because it pauses to stay within the free quota.

**Score: 29 of 30**, measured on 24 December 2026 with `gemini-3.5-flash-lite`. The [Results page](https://resolveai-store.streamlit.app/results) shows every question and answer.

- **First run, 28 of 30.** The assistant said that socks can be returned, because the returns document did not say that socks count as innerwear. It also left the total out of a reply about the cart. The document and the shop agent's instructions were corrected.
- **Second run, 29 of 30.** Both pass now. "My payment failed but the money was taken. What now?" went to the order agent, which asked the visitor to sign in. The same question passed in the first run, so the router is not fully consistent on it.

Distance alone cannot tell which questions the documents answer: the furthest match for an answerable question was 0.365, and the closest match for an unanswerable one was 0.337. So `MAX_DISTANCE` stays loose at 0.5, and the model must also say when the passages do not hold the answer.

## Put it online

1. Create a free Postgres database on [Neon](https://neon.com) and copy its connection string. A region in the US is closest to Streamlit's servers.
2. Sign in to [Streamlit Community Cloud](https://share.streamlit.io) with GitHub and create an app from this repository, with `app.py` as the main file and Python 3.11.
3. In the app's **Secrets** box, paste the lines from `.streamlit/secrets.toml.example` and fill them in.

The app creates its tables on the first start. Free hosting can clear local files, so orders and refunds are kept in Neon, and the search index is rebuilt from the documents.

## Limits

- Conversations are kept in memory and end when the app restarts.
- Payment status updates when Razorpay sends the customer back or they press **I have paid**. There are no webhooks.
- The team can mark an order as shipped, but not as delivered.
- The Team page has one shared password. A real store would need separate accounts.
