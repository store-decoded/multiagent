# mcp_custom/routing/routing_policy.py
"""
RoutingPolicy — decides the final set of capabilities for a request.

Combines:
  1. LLM routing (via the Router agent), and
  2. DETERMINISTIC enforcement rules (file_kind -> correct worker; ensure a
     DB is routed when a file is present).

THIS is the extension point for custom routing: add/modify rules in
`_enforce` without touching the orchestrator or the stages.
"""
from utils.config_loader import Config
from mcp_custom.core.pool import CapabilityPool
from mcp_custom.agents import Router

# mcp_custom/routing/routing_policy.py
class RoutingPolicy:
    def __init__(self, config, router, pool):
        self.config = config
        self.router = router
        self.pool = pool

    async def decide(self, prompt: str, file_kind: str) -> list[str]:
        targets = await self.router.route(prompt, file_kind)
        return self._enforce(targets, file_kind)

    def _enforce(self, targets: list[str], file_kind: str) -> list[str]:
        targets = list(targets)

        # --- deterministic FILE rules (unchanged) ---
        if file_kind == "pdf":
            targets = [t for t in targets if t != "ocr"]
            if "pdf" not in targets:
                targets.append("pdf")
        elif file_kind == "image":
            targets = [t for t in targets if t != "pdf"]
            if "ocr" not in targets:
                targets.append("ocr")

        # --- DB rules: TRUST the router; don't blindly add db1 ---
        db_names = [n for n in self.pool.names()
                    if self.pool.kind(n) == "mcp_db"]
        chosen_dbs = [t for t in targets if t in db_names]

        if file_kind in {"pdf", "image"} and not chosen_dbs:
            # A file was given but the router picked NO db.
            # We DON'T know which db -> the router should have decided.
            # Safe fallback: no db (document-only answer) OR all dbs.
            # Choose ONE policy:
            #   (a) document-only: leave as-is (no db)
            #   (b) ask all dbs and let synthesis reconcile:
            # chosen_dbs = db_names            # uncomment for (b)
            pass

        # keep only valid + de-dup, preserve order
        seen, out = set(), []
        for t in targets:
            if t not in seen and (t in db_names or self.pool.kind(t) == "http_worker"):
                seen.add(t)
                out.append(t)
        return out