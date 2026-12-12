"""Configuration for TokenVis, read from the environment.

No secret is ever hard-coded here. Copy .env.example to .env and fill it in.
"""
import os


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def load_dotenv(path: str = ".env") -> None:
    """Minimal .env loader (no extra dependency). Existing env vars win."""
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                os.environ.setdefault(key, value)
    except FileNotFoundError:
        pass


def egress_proxy() -> str | None:
    """Egress proxy from the runtime environment (read at runtime, never
    written to a file). Needed because httpx cannot parse this VM's NO_PROXY
    list (it contains IPv6 literals like [::1] that break its URL parser),
    so clients must run with trust_env=False and an explicit proxy."""
    import os

    return os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY") or None


def ssl_verify():
    """TLS verification bundle. The egress proxy terminates TLS with its own
    CA, which is in the system bundle but NOT in certifi's (httpx default).
    Use the system bundle when present."""
    import os

    path = "/etc/ssl/certs/ca-certificates.crt"
    return path if os.path.exists(path) else True


class Settings:
    def __init__(self) -> None:
        load_dotenv()
        self.coingecko_base_url = _env(
            "COINGECKO_BASE_URL", "https://api.coingecko.com/api/v3"
        )
        self.coingecko_api_key = _env("COINGECKO_API_KEY")
        self.llm_base_url = _env("LLM_BASE_URL", "https://tokenharbor.ai/v1")
        self.llm_api_key = _env("LLM_API_KEY")
        self.llm_model = _env("LLM_MODEL", "deepseek-v4.1-flash:free")

    @property
    def coingecko_key_header(self) -> str:
        """Pro keys use x-cg-pro-api-key; demo keys on the public base use
        x-cg-demo-api-key. The base URL decides which one applies."""
        if "pro-api" in self.coingecko_base_url:
            return "x-cg-pro-api-key"
        return "x-cg-demo-api-key"


settings = Settings()
