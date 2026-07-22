# mcp_custom/routing/file_detector.py
"""
FileDetector — deterministic mapping of a file path to a 'file_kind'.
Pure, side-effect-free, trivially testable. Used by the routing policy.
"""
import os

_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".tiff", ".bmp"}


class FileDetector:
    @staticmethod
    def detect(path: str | None) -> str:
        if not path:
            return "none"
        ext = os.path.splitext(path)[1].lower()
        if ext == ".pdf":
            return "pdf"
        if ext in _IMAGE_EXTS:
            return "image"
        return "unknown"