"""CoinGecko client for TokenVis.

Two modes, same code:
- Public mode (no key): /coins/solana/contract/{address}, /simple/price,
  /coins/{id}/market_chart, /coins/markets, /search. Verified live 2026-12-08.
- Pro mode (COINGECKO_API_KEY set + pro base URL): the onchain endpoints
  (/onchain/networks/solana/tokens/{address}, /info, token_price, wallet
  balances) are attempted first. They return HTTP 401 without a key, so the
  snapshot degrades gracefully to the contract endpoint and records exactly
  which source each number came from (adapted from the market-agent recipe's
  citation pattern: every number cites its call).

Solana network id is "solana" everywhere (per the Long Tail Builder Kit).
"""
from __future__ import annotations

import httpx

from .settings import egress_proxy, ssl_verify

SOLANA_NETWORK = "solana"

# Competitor set, every id verified live against /coins/markets or /coins/{id}
# on 2026-12-08. dogwifhat's id is "dogwifcoin" (NOT "dogwifhat").
COMPETITORS = [
    {"id": "bonk", "symbol": "BONK", "name": "Bonk"},
    {"id": "dogwifcoin", "symbol": "WIF", "name": "dogwifhat"},
    {"id": "pudgy-penguins", "symbol": "PENGU", "name": "Pudgy Penguins"},
    {"id": "book-of-meme", "symbol": "BOME", "name": "BOOK OF MEME"},
    {"id": "popcat", "symbol": "POPCAT", "name": "Popcat"},
    {"id": "cat-in-a-dogs-world", "symbol": "MEW", "name": "cat in a dogs world"},
    {"id": "myro", "symbol": "MYRO", "name": "MYRO"},
]

def _f(value) -> float | None:
    """CoinGecko onchain numbers arrive as strings; normalize to float."""
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def normalize_pool(pool: dict) -> dict:
    """One pool object from /onchain/.../tokens/{addr}/pools (or the
    included[] of include=top_pools). Field names verified live against
    the Analyst plan on 2026-12-13, probe probes/onchain-pools-live.json."""
    a = pool.get("attributes", {}) or {}
    dex = ((pool.get("relationships") or {}).get("dex") or {}).get("data") or {}
    vol = a.get("volume_usd") or {}
    tx = (a.get("transactions") or {}).get("h24") or {}
    return {
        "name": a.get("name"),
        "address": a.get("address"),
        "dex": dex.get("id"),
        "reserve_usd": _f(a.get("reserve_in_usd")),
        "volume_24h_usd": _f(vol.get("h24")),
        "price_change_24h_pct": _f((a.get("price_change_percentage") or {}).get("h24")),
        "buys_24h": tx.get("buys"),
        "sells_24h": tx.get("sells"),
        "unique_traders_24h": tx.get("unique_traders"),
        "pool_created_at": a.get("pool_created_at"),
    }


def normalize_onchain(token_attrs: dict, pools: list, info_attrs: dict | None) -> dict:
    """Clean onchain block for the snapshot. Shapes verified live
    2026-12-13: probes/onchain-token-live.json, onchain-pools-live.json,
    onchain-token-info-live.json (BONK, Analyst plan)."""
    top = sorted(
        (normalize_pool(p) for p in pools),
        key=lambda p: p["reserve_usd"] or 0,
        reverse=True,
    )[:5]
    out = {
        "price_usd": _f(token_attrs.get("price_usd")),
        "total_reserve_usd": _f(token_attrs.get("total_reserve_in_usd")),
        "volume_24h_usd": _f((token_attrs.get("volume_usd") or {}).get("h24")),
        "market_cap_usd": _f(token_attrs.get("market_cap_usd")),
        "fdv_usd": _f(token_attrs.get("fdv_usd")),
        "normalized_total_supply": _f(token_attrs.get("normalized_total_supply")),
        "top_pools": top,
    }
    if info_attrs:
        holders = info_attrs.get("holders") or {}
        dist = holders.get("distribution_percentage") or {}
        out["holders"] = {
            "count": holders.get("count"),
            "top_10_pct": _f(dist.get("top_10")),
            "rest_pct": _f(dist.get("rest")),
            "last_updated": holders.get("last_updated"),
        }
        out["gt_score"] = _f(info_attrs.get("gt_score"))
        out["mint_authority"] = info_attrs.get("mint_authority")
        out["freeze_authority"] = info_attrs.get("freeze_authority")
        out["is_honeypot"] = info_attrs.get("is_honeypot")
        out["developer_holding_pct"] = _f(info_attrs.get("developer_holding_percentage"))
    return out


class TokenNotFound(Exception):
    pass


class CoinGecko:
    def __init__(self, base_url: str, api_key: str = "", key_header: str = "x-cg-pro-api-key"):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.key_header = key_header
        self._client = httpx.Client(
            timeout=30.0,
            follow_redirects=False,
            trust_env=False,
            proxy=egress_proxy(),
            verify=ssl_verify(),
        )
        self._calls: list[dict] = []

    def _headers(self) -> dict:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers[self.key_header] = self.api_key
        return headers

    def get(self, path: str, params: dict | None = None) -> tuple[int, dict]:
        """One GET. Returns (status, json). Records the call for citations."""
        call_id = f"c{len(self._calls) + 1}"
        resp = self._client.get(
            self.base_url + path, params=params or {}, headers=self._headers()
        )
        if resp.status_code in (401, 403) and "pro-api" in self.base_url \
                and not path.startswith("/onchain/"):
            # Key expired or wrong: market endpoints still work keyless on
            # the public base, so the snapshot degrades instead of dying.
            resp = self._client.get(
                "https://api.coingecko.com/api/v3" + path,
                params=params or {},
                headers={"Accept": "application/json"},
            )
        try:
            data = resp.json()
        except ValueError:
            data = {"raw": resp.text[:500]}
        self._calls.append({"id": call_id, "endpoint": path, "status": resp.status_code})
        return resp.status_code, data if isinstance(data, dict) else {"data": data}

    @property
    def calls(self) -> list[dict]:
        return list(self._calls)

    def snapshot(self, address: str) -> dict:
        """Market + onchain snapshot for one Solana token contract address."""
        self._calls = []
        onchain: dict | None = None
        onchain_available = False

        if self.api_key:
            status, data = self.get(
                f"/onchain/networks/{SOLANA_NETWORK}/tokens/{address}",
                {"include": "top_pools"},
            )
            token_attrs = {}
            pools: list = []
            if status == 200 and data.get("data"):
                token_attrs = data["data"].get("attributes", {}) or {}
                pools = data.get("included") or []
                onchain_available = True
            status, pools_resp = self.get(
                f"/onchain/networks/{SOLANA_NETWORK}/tokens/{address}/pools"
            )
            if status == 200 and isinstance(pools_resp.get("data"), list):
                # Fuller list than include=top_pools (20 vs 3 for BONK).
                pools = pools_resp["data"]
                onchain_available = True
            info_attrs = None
            status, info = self.get(
                f"/onchain/networks/{SOLANA_NETWORK}/tokens/{address}/info"
            )
            if status == 200 and info.get("data"):
                info_attrs = info["data"].get("attributes", {}) or {}
                onchain_available = True
            if onchain_available:
                onchain = normalize_onchain(token_attrs, pools, info_attrs)
        # Without a key the onchain endpoints return 401 (verified live), so
        # they are skipped entirely in public mode and the contract endpoint
        # below is the source of truth.

        status, contract = self.get(f"/coins/solana/contract/{address}")
        if status == 404:
            raise TokenNotFound(f"no CoinGecko listing for contract {address}")
        if status != 200:
            raise RuntimeError(f"CoinGecko /coins/solana/contract returned {status}")
        market = contract.get("market_data", {}) or {}
        coin_id = contract.get("id")

        chart_points: list = []
        if coin_id:
            status, chart = self.get(
                f"/coins/{coin_id}/market_chart",
                {"vs_currency": "usd", "days": 7},
            )
            if status == 200:
                prices = chart.get("prices", []) or []
                # Downsample to at most 48 points for the sparkline.
                step = max(1, len(prices) // 48)
                chart_points = [p[1] for p in prices[::step]]

        comparables: list = []
        status, mkts = self.get(
            "/coins/markets",
            {
                "vs_currency": "usd",
                "category": "solana-meme-coins",
                "order": "market_cap_desc",
                "per_page": 10,
                "page": 1,
            },
        )
        if status == 200 and isinstance(mkts.get("data"), list):
            comparables = [
                {
                    "id": m["id"],
                    "symbol": m["symbol"].upper(),
                    "name": m["name"],
                    "market_cap_usd": m.get("market_cap"),
                }
                for m in mkts["data"]
            ]

        usd = lambda d, k: (d or {}).get(k, {}).get("usd") if isinstance(d, dict) else None
        return {
            "address": address,
            "coin_id": coin_id,
            "name": contract.get("name"),
            "symbol": (contract.get("symbol") or "").upper(),
            "image": (contract.get("image") or {}).get("large"),
            "homepage": ((contract.get("links") or {}).get("homepage") or [None])[0],
            "categories": contract.get("categories") or [],
            "price_usd": usd(market, "current_price"),
            "market_cap_usd": usd(market, "market_cap"),
            "fdv_usd": usd(market, "fully_diluted_valuation"),
            "volume_24h_usd": usd(market, "total_volume"),
            "change_24h_pct": market.get("price_change_percentage_24h"),
            "change_7d_pct": market.get("price_change_percentage_7d"),
            "market_cap_rank": market.get("market_cap_rank"),
            "circulating_supply": market.get("circulating_supply"),
            "sparkline_7d_usd": chart_points,
            "onchain": onchain,
            "onchain_available": onchain_available,
            "comparables": comparables,
            "sources": self.calls,
        }

    def wallet_holdings(self, address: str) -> dict:
        """Top holdings of a Solana wallet (read-only). Analyst+ endpoint:
        without a Pro key it is unavailable, and the response says so plainly
        instead of failing the run (market-agent recipe pattern)."""
        if not self.api_key:
            return {
                "available": False,
                "reason": "wallet balances need a CoinGecko Pro (Analyst) key; "
                "claim the free hackathon key and set COINGECKO_API_KEY.",
            }
        status, data = self.get(
            f"/onchain/wallets/{address}/balances",
            {"networks": SOLANA_NETWORK, "per_page": 100, "value_usd_min": 1},
        )
        if status != 200:
            return {"available": False, "reason": f"CoinGecko returned HTTP {status}."}
        attrs = (data.get("data") or {}).get("attributes", {}) or {}
        holdings = [
            {
                "symbol": b.get("symbol"),
                "address": b.get("address"),
                "coingecko_coin_id": b.get("coingecko_coin_id"),
                "balance": b.get("balance"),
                "price_usd": b.get("price_usd"),
                "value_usd": b.get("value_usd"),
                "change_24h_pct": b.get("h24_price_change_percentage"),
            }
            for b in (attrs.get("balances") or [])
        ]
        return {
            "available": True,
            "address": address,
            "total_value_usd": attrs.get("total_value_usd"),
            "total_holdings": attrs.get("total_holdings"),
            "holdings": holdings,
            "sources": self.calls,
        }
