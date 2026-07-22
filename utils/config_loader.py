# config_loader.py
from pathlib import Path

import yaml
from pydantic import BaseModel, computed_field, Field


# ---------------------------------------------------------------------------
# Capability models — URL computed from parts
# ---------------------------------------------------------------------------
class MCPDatabase(BaseModel):
    kind: str = "mcp_db"
    host: str
    port: int
    path: str = "/mcp"
    description: str

    @computed_field
    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}{self.path}"


class HTTPWorkerCfg(BaseModel):
    kind: str = "http_worker"
    host: str
    port: int
    path: str
    file_field: str = "request"
    part_content_type: str = "multipart/form-data"
    validator: str | None = None
    description: str

    @computed_field
    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}{self.path}"


# ---------------------------------------------------------------------------
# Sub-sections
# ---------------------------------------------------------------------------
class OpenAISettings(BaseModel):
    api_key: str
    base_url: str = "https://api.avalai.ir/v1"


class ModelSettings(BaseModel):
    router: str = "gpt-4o-mini"
    subagent: str = "gpt-4o"
    synth: str = "gpt-4o"


class LimitSettings(BaseModel):
    max_subagent_steps: int = 10
    tool_output_cap: int = 20000


# ---------------------------------------------------------------------------
# The single Config object — this is what the whole app shares
# ---------------------------------------------------------------------------
class Config(BaseModel):
    openai: OpenAISettings
    models: ModelSettings = ModelSettings()
    limits: LimitSettings = LimitSettings()
    capabilities: dict[str, MCPDatabase | HTTPWorkerCfg]

    # ---- loader ----
    @classmethod
    def from_yaml(cls, path: str | Path) -> "Config":
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Config file not found: {p}")
        with p.open("r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        return cls.model_validate(_dispatch_capabilities(raw))

    # ---- convenience accessors ----
    def capability_descriptions(self) -> dict[str, str]:
        return {name: cap.description for name, cap in self.capabilities.items()}

    def capabilities_as_dict(self) -> dict[str, dict]:
        """Plain-dict view (with computed url) for code that expects dicts."""
        return {
            name: cap.model_dump() | {"url": cap.url}
            for name, cap in self.capabilities.items()
        }


# ---------------------------------------------------------------------------
# Helper: pick the right model class per capability "kind"
# (Pydantic needs help choosing between the union members)
# ---------------------------------------------------------------------------
_CAPABILITY_TYPES = {
    "mcp_db": MCPDatabase,
    "http_worker": HTTPWorkerCfg,
}


def _dispatch_capabilities(raw: dict) -> dict:
    """Validate each capability with the correct model based on its 'kind'."""
    caps_in = raw.get("capabilities", {})
    caps_out = {}
    for name, cfg in caps_in.items():
        kind = cfg.get("kind")
        model_cls = _CAPABILITY_TYPES.get(kind)
        if model_cls is None:
            raise ValueError(
                f"Capability {name!r} has unknown kind {kind!r}. "
                f"Allowed: {list(_CAPABILITY_TYPES)}"
            )
        caps_out[name] = model_cls(**cfg)
    raw = dict(raw)
    raw["capabilities"] = caps_out
    return raw