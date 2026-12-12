#!/usr/bin/env python3
"""End-to-end verification of POST /api/visibility against the live APIs.

The LLM key is resolved in-memory via the Muse credential surrogate (the
same mechanism the TokenHarbor connector helper uses) and patched onto the
app settings object only — it is never written to a file or an env var.
Run: .venv/bin/python runs/verify-visibility.py
"""
import json
import sys

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
sys.path.insert(0, ".")
from dynamic_credentials import dynamic_credential_entry  # noqa: E402

from app import settings as settings_mod  # noqa: E402
from app.main import app  # noqa: E402

ADDR = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"


def main() -> int:
    entry = dynamic_credential_entry("custom.tokenharbor")
    surrogate = str(entry["surrogate"]).strip()
    assert surrogate.startswith("hsurr:"), "not a surrogate"
    # In-memory only: the surrogate is swapped for the real key by the
    # runtime on approved requests to tokenharbor.ai.
    settings_mod.settings.llm_api_key = surrogate

    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        resp = client.post(
            "/api/visibility", json={"address": ADDR, "num_prompts": 3}
        )
        print("HTTP:", resp.status_code)
        data = resp.json()
        with open("runs/visibility-bonk.json", "w") as fh:
            json.dump(data, fh, indent=2)
        if resp.status_code != 200:
            print("ERROR:", json.dumps(data)[:500])
            return 1
        print("token:", data["token"])
        print("visibility_score:", data["visibility_score"],
              "| mentions:", data["mentions"], "/", data["total_prompts"])
        print("competitors_named:", data["competitors_named"])
        print("gaps:", data["gaps"])
        for p in data["per_prompt"]:
            print("-", "mentioned" if p["mentioned"] else "not mentioned",
                  "|", p["prompt"][:60])
    print("saved runs/visibility-bonk.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
