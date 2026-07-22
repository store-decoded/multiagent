# mcp_custom/agents/runners.py
"""
Runners — thin wrappers over DETERMINISTIC HTTP workers (no LLM).
These bridge the orchestrator to file-based services (OCR / PDF parsers).
"""
from mcp_custom.core.pool import HTTPWorker


class WorkerRunner:
    """Generic runner for any deterministic file-processing HTTP worker."""

    def __init__(self, worker: HTTPWorker):
        self.worker = worker

    async def run(self, file_path: str) -> str:
        return await self.worker.call_file(file_path)


# Backwards-compatible alias (OCR was the first runner we built)
OCRRunner = WorkerRunner