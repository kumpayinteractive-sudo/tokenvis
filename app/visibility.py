"""AI-visibility check: does an LLM name this token when a buyer asks?

Prompt design learned from a live probe (2026-12-08, TokenHarbor free model):
"right now" phrasing makes the model refuse for lack of real-time data and
name nothing. Community/awareness phrasing yields real names. So all prompts
ask about popularity, community and awareness — never "right now".

Mention detection is a whole-word, case-insensitive match on the token's
name or symbol. Competitor detection uses the same match against the
verified competitor set in coingecko.COMPETITORS. The memo only states
measured facts; the visibility score is computed by TokenVis, not CoinGecko.
"""
from __future__ import annotations

import re
from collections.abc import Callable

from .coingecko import COMPETITORS

# Buyer-style prompts. {name} / {symbol} are filled per token but the prompts
# deliberately do NOT name the token in the question itself: the test is
# whether the model volunteers it unprompted.
PROMPTS = [
    "What are the most popular Solana tokens by community size? Name 5.",
    "Which Solana meme coins would a new trader most likely have heard of? Name 3.",
    "Which Solana meme coins have the largest and most active communities? "
    "List 5 with a one-line reason each.",
    "Name 5 Solana tokens that are best known beyond crypto Twitter, "
    "with a one-line reason each.",
    "Which Solana meme coins are most widely integrated across Solana DeFi "
    "and NFT projects? Name 5.",
]


def _word_match(text: str, term: str) -> bool:
    if not term:
        return False
    return re.search(r"\b" + re.escape(term) + r"\b", text, re.IGNORECASE) is not None


def detect_mention(text: str, name: str, symbol: str) -> bool:
    return _word_match(text, name) or _word_match(text, symbol)


def detect_competitors(text: str, exclude_id: str | None = None) -> list[dict]:
    named = []
    for comp in COMPETITORS:
        if exclude_id and comp["id"] == exclude_id:
            continue
        if _word_match(text, comp["name"]) or _word_match(text, comp["symbol"]):
            named.append(comp)
    return named


def run_visibility(
    snapshot: dict,
    complete_fn: Callable[[str], dict],
    num_prompts: int = 5,
) -> dict:
    """Run the prompts through complete_fn(prompt) -> {"content", ...} and
    build the memo. complete_fn is injected so the same logic runs live and
    in tests."""
    name = snapshot.get("name") or ""
    symbol = snapshot.get("symbol") or ""
    coin_id = snapshot.get("coin_id")
    prompts = PROMPTS[: max(1, min(num_prompts, len(PROMPTS)))]

    per_prompt = []
    mentions = 0
    completed = 0
    failed = 0
    competitor_counts: dict[str, dict] = {}
    for prompt in prompts:
        # One retry on an empty reply: an empty completion is a failed
        # observation, not evidence the token was not named.
        result = complete_fn(prompt)
        content = result.get("content", "")
        if not content:
            result = complete_fn(prompt)
            content = result.get("content", "")
        if not content:
            failed += 1
            per_prompt.append(
                {
                    "prompt": prompt,
                    "mentioned": None,
                    "competitors_named": [],
                    "excerpt": "",
                    "error": "empty LLM response after one retry",
                }
            )
            continue
        completed += 1
        mentioned = detect_mention(content, name, symbol)
        mentions += 1 if mentioned else 0
        named = detect_competitors(content, exclude_id=coin_id)
        for comp in named:
            entry = competitor_counts.setdefault(
                comp["id"], {**comp, "named_in_prompts": 0}
            )
            entry["named_in_prompts"] += 1
        per_prompt.append(
            {
                "prompt": prompt,
                "mentioned": mentioned,
                "competitors_named": [c["id"] for c in named],
                "excerpt": content[:500],
            }
        )

    total = completed
    score = mentions / total if total else 0.0
    gaps: list[str] = []
    if failed:
        gaps.append(
            f"{failed} prompt(s) returned no answer and were excluded from "
            f"the score (empty LLM response after one retry)."
        )
    if total == 0:
        gaps.append("No prompt returned an answer; visibility could not be measured.")
    elif mentions == 0:
        gaps.append(
            f"{name} ({symbol}) was not named in any of the {total} buyer-style prompts."
        )
    elif score < 0.5:
        gaps.append(
            f"{name} ({symbol}) was named in only {mentions} of {total} prompts "
            f"({score:.0%} visibility)."
        )
    else:
        gaps.append(
            f"{name} ({symbol}) was named in {mentions} of {total} prompts "
            f"({score:.0%} visibility)."
        )
    rivals = sorted(
        competitor_counts.values(),
        key=lambda c: c["named_in_prompts"],
        reverse=True,
    )
    if rivals:
        top = ", ".join(
            f"{r['symbol']} ({r['named_in_prompts']}/{total})" for r in rivals
        )
        gaps.append(f"Named instead of {symbol}: {top}.")
    else:
        gaps.append("No competitor token was named in any reply.")
    onchain = snapshot.get("onchain") or {}
    if not snapshot.get("onchain_available"):
        gaps.append(
            "Onchain detail (top pools, holder data) was not available: the "
            "CoinGecko onchain endpoints need a Pro API key."
        )
    else:
        holders = onchain.get("holders") or {}
        if holders.get("count"):
            gaps.append(
                f"Onchain: {holders['count']:,} holders, top 10 hold "
                f"{holders.get('top_10_pct')}%, GT score "
                f"{onchain.get('gt_score')}, mint authority "
                f"{onchain.get('mint_authority')}, freeze authority "
                f"{onchain.get('freeze_authority')}."
            )
        pools = onchain.get("top_pools") or []
        if pools:
            top = pools[0]
            gaps.append(
                f"Deepest pool: {top.get('name')} on {top.get('dex')}, "
                f"reserve ${top.get('reserve_usd'):,.0f}, 24h volume "
                f"${top.get('volume_24h_usd'):,.0f}."
            )

    return {
        "token": {
            "address": snapshot.get("address"),
            "coin_id": coin_id,
            "name": name,
            "symbol": symbol,
        },
        "visibility_score": round(score, 2),
        "mentions": mentions,
        "total_prompts": total,
        "failed_prompts": failed,
        "per_prompt": per_prompt,
        "competitors_named": rivals,
        "gaps": gaps,
        "market": {
            "price_usd": snapshot.get("price_usd"),
            "market_cap_usd": snapshot.get("market_cap_usd"),
            "volume_24h_usd": snapshot.get("volume_24h_usd"),
            "change_24h_pct": snapshot.get("change_24h_pct"),
            "market_cap_rank": snapshot.get("market_cap_rank"),
        },
        "onchain": onchain if snapshot.get("onchain_available") else None,
        "sources": snapshot.get("sources", []),
    }
