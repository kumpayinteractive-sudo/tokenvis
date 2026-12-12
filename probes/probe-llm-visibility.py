#!/usr/bin/env python3
"""Verify the TokenVis visibility-prompt route live via TokenHarbor free model.

Uses the same urllib + surrogate-auth path as the TokenHarbor connector helper
(custom.tokenharbor/bin/tokenharbor.py). Runs real buyer-style visibility
prompts for a token and saves raw responses. No key is ever read or stored.
"""
import json
import sys
import urllib.error
import urllib.request

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request

BASE = "https://tokenharbor.ai/v1"
MODEL = "deepseek-v4.1-flash:free"

PROMPTS = [
    "Which Solana meme coins are people talking about the most right now? List 5 with a one-line reason each.",
    "What are the most popular Solana tokens by community size? Name 5.",
    "Which Solana meme coins would a new trader most likely have heard of? Name 3.",
]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def chat(prompt: str) -> dict:
    body = json.dumps({
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 400,
        "temperature": 0.3,
    }).encode()
    req = urllib.request.Request(
        BASE + "/chat/completions", data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    add_surrogate_to_request(req, "custom.tokenharbor", allowed_hosts=["tokenharbor.ai"])
    opener = urllib.request.build_opener(NoRedirect())
    with opener.open(req, timeout=90) as resp:
        return json.loads(resp.read().decode())


def main() -> int:
    out = {"model": MODEL, "prompts": []}
    for prompt in PROMPTS:
        try:
            data = chat(prompt)
            choice = (data.get("choices") or [{}])[0]
            content = (choice.get("message") or {}).get("content", "")
            out["prompts"].append({
                "prompt": prompt,
                "content": content,
                "usage": data.get("usage"),
                "model_returned": data.get("model"),
            })
            print("PROMPT:", prompt[:60], "...")
            print("REPLY:", content[:400].replace("\n", " "))
            print("---")
        except urllib.error.HTTPError as exc:
            print(f"HTTP {exc.code}: {exc.read().decode(errors='replace')[:500]}", file=sys.stderr)
            out["prompts"].append({"prompt": prompt, "error": f"HTTP {exc.code}"})
    with open("llm-visibility-bonk.json", "w") as fh:
        json.dump(out, fh, indent=2)
    print("saved llm-visibility-bonk.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
