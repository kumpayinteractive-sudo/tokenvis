# TokenVis — AI-visibility agent for Solana tokens

Long Tail hackathon (CoinGecko API × Superteam), **AI Agents track**.
Submissions close 15 Dec 2026, 23:59 UTC. Built 8 Dec 2026, day 1. Slice 2 (onchain) wired 13 Dec 2026.

## What it does

Paste a Solana token contract address. The agent:

1. Pulls CoinGecko market data for the token (price, 24h change, market cap,
   FDV, volume, 7-day sparkline, same-category comparables) — and, with a
   Pro key, onchain data (top pools, token info, wallet balances).
2. Asks an LLM five buyer-style questions (popularity, community, awareness
   — never "right now", which makes models refuse) and records whether the
   token is named, and which competitors get named instead.
3. Writes a one-page memo: visibility score (mentioned X of 5 prompts),
   market snapshot with every figure citing the CoinGecko call it came from,
   and the gaps. Bonus: paste a Solana wallet address (read-only) and the
   agent lists its holdings — with a Pro key; without one it says so plainly
   instead of failing.

Every number cites its source call (adapted from the market-agent recipe's
citation pattern). Scores are computed by TokenVis, not CoinGecko.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env   # fill in keys (see below)
```

## Run

```bash
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# open http://127.0.0.1:8000/
```

## Keys

| Key | Required? | Notes |
| --- | --- | --- |
| `COINGECKO_API_KEY` | No | Public API works without it (onchain endpoints stay off, HTTP 401). With the Analyst key set + `COINGECKO_BASE_URL=https://pro-api.coingecko.com/api/v3`, onchain top pools, holder data and wallet scan turn on. Key claimed 12 Dec 2026, access through 31 Dec 2026. If the key expires, market data falls back to the public API automatically. |
| `LLM_API_KEY` | Yes, for `/api/visibility` | TokenHarbor key. Free model `deepseek-v4.1-flash:free` works (verified live 2026-12-08). Without it the endpoint returns 503 with a clear message. |

No key is ever committed. `.env` is git-ignored.

## Endpoints

- `GET /` — single-page UI
- `GET /api/health` — config status (which keys are set, never values)
- `GET /api/token/{solana contract address}` — market snapshot
- `POST /api/visibility` — `{"address": "...", "num_prompts": 5}` → memo
- `GET /api/wallet/{solana wallet address}` — holdings (Pro key) or an honest unavailable note

## How CoinGecko API is used

- Token snapshot: `/coins/solana/contract/{address}` (works keyless),
  `/coins/{id}/market_chart` (7-day sparkline), `/coins/markets`
  (same-category comparables, category `solana-meme-coins`).
- With a Pro key: `/onchain/networks/solana/tokens/{address}`
  (`include=top_pools`), `/onchain/networks/solana/tokens/{address}/pools`
  (top 5 by reserve: DEX, reserve, 24h volume, buys/sells, traders),
  `/info` (holder count and distribution, GT score, mint/freeze authority,
  honeypot flag, developer holding), `/onchain/wallets/{address}/balances`.
  The visibility memo cites the deepest pool and holder concentration.
- Market data is core to the product: the memo's snapshot, comparables and
  every cited figure come from CoinGecko. Data shown is attributed to
  CoinGecko API in the UI.

## How Solana is used

- Tokens are addressed by Solana contract address; network id `solana` on
  all onchain paths; wallet holdings are read from Solana wallet addresses
  (read-only, no transactions, no private keys).

## Verified live (2026-12-08, probes in `probes/`)

- Public endpoints keyless: `/search`, `/coins/bonk` (contract address
  `DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263` taken from the API itself),
  `/coins/solana/contract/{address}` (BONK mcap ~$171M), `/simple/price`,
  `/coins/{id}/market_chart` (169 points / 7d), `/coins/markets`,
  `/search/trending`, `/coins/categories` (category id `solana-meme-coins`).
- Competitor ids verified: bonk, dogwifcoin (WIF — the id is `dogwifcoin`,
  not `dogwifhat`), pudgy-penguins, book-of-meme, popcat,
  cat-in-a-dogs-world, myro.
- Onchain endpoints return **HTTP 401 without a key** (`/onchain/.../tokens/{address}`,
  `/info`, `token_price`, wallet balances) — the app degrades to the
  contract endpoint and records this.
- TokenHarbor free model `deepseek-v4.1-flash:free`: live chat completion
  OK (10 tokens on the test call). Real visibility prompts run for BONK:
  first run 2 of 3 mentioned (one prompt returned an empty reply — the app
  now retries once and excludes empty replies from the score instead of
  counting them as "not mentioned"); re-run 3 of 3 mentioned, score 1.0,
  competitors named WIF 3/3, POPCAT 2/3, MEW 1/3.
- `GET /api/token/{BONK}` and `POST /api/visibility` verified end-to-end
  against the live APIs (see `runs/`). No-key behavior verified over HTTP:
  visibility returns 503 with a clear message, wallet returns an honest
  unavailable note, `GET /` returns 200.

## Verified live (2026-12-13, slice 2)

- Analyst key connected; onchain endpoints return 200 with real data
  (probes `onchain-pools-live.json`, `onchain-token-live.json`,
  `onchain-token-info-live.json`). BONK: 20 pools returned, top pool
  Bonk/SOL on Orca, 1,015,303 holders, top 10 hold 40.38%, GT score 59.3,
  mint and freeze authority both "no".
- Normalizers verified against those recorded live probes
  (`runs/onchain-normalized-bonk.json`). The app itself was tested locally
  without the key (the stored key is not readable): snapshot, comparables
  and sparkline live from the public API, `onchain_available: false`,
  wallet returns the honest unavailable note, index 200.
- Invalid-key degradation tested: onchain calls 401, market calls fall
  back to the public base and the snapshot still returns 200.

## Not yet verified / needs the user

- End-to-end onchain run inside the deployed app (needs Dipa to set
  `COINGECKO_API_KEY` + `LLM_API_KEY` in the deploy env himself).
- Superteam Earn profile + submission on the AI Agents track listing.
- Deployment (live link for the submission) — Railway or Coolify.
- Demo video (≤3 min, screen recording; Muse video generation is
  unavailable for this account).
- Screenshots for this README (2–4 required by the kit rules).

## Screenshots

TODO — add 2–4 screenshots of the UI and a sample memo before submitting.
