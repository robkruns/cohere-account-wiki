"""Versioned North doc pack loader (.tar) with latest-version drift detection."""

from __future__ import annotations

import json
import tarfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from docpacks.build_docpacks import DOCPACKS_DIR, LATEST_VERSION, build_all_docpacks


@dataclass
class DocChunk:
    doc_id: str
    topic: str
    filename: str
    version: str
    line_start: int
    line_end: int
    text: str


class DocPackIndex:
    """Reads `docpacks/north-<version>.tar` and compares topics against latest docs."""

    def __init__(self, tar_path: Path, latest_tar_path: Optional[Path] = None) -> None:
        self.tar_path = tar_path
        if not self.tar_path.exists():
            build_all_docpacks(DOCPACKS_DIR)
        self.latest_tar_path = latest_tar_path or (DOCPACKS_DIR / f"north-{LATEST_VERSION}.tar")
        if not self.latest_tar_path.exists():
            build_all_docpacks(DOCPACKS_DIR)

        self.manifest: Dict[str, Any] = {}
        self.latest_manifest: Dict[str, Any] = {}
        self.chunks: List[DocChunk] = []
        self._load()

    def _read_tar_files(self, path: Path) -> Dict[str, str]:
        files: Dict[str, str] = {}
        with tarfile.open(path, "r") as tf:
            for member in tf.getmembers():
                if member.isfile():
                    f = tf.extractfile(member)
                    if f is not None:
                        short_name = Path(member.name).name
                        files[short_name] = f.read().decode("utf-8")
        return files

    def _load(self) -> None:
        files = self._read_tar_files(self.tar_path)
        self.manifest = json.loads(files.get("manifest.json", "{}"))
        version = str(self.manifest.get("version") or "unknown")

        latest_files = self._read_tar_files(self.latest_tar_path)
        self.latest_manifest = json.loads(latest_files.get("manifest.json", "{}"))

        self.chunks = []
        for fname, content in sorted(files.items()):
            if not fname.endswith(".md"):
                continue
            topic = Path(fname).stem
            lines = content.splitlines()
            # Chunk by paragraph / section preserving exact 1-based line numbers
            start = 1
            buf: List[str] = []
            for idx, line in enumerate(lines, start=1):
                if not line.strip() and buf:
                    self.chunks.append(
                        DocChunk(
                            doc_id=f"doc:{version}:{fname}:L{start}-{idx - 1}",
                            topic=topic,
                            filename=fname,
                            version=version,
                            line_start=start,
                            line_end=idx - 1,
                            text="\n".join(buf),
                        )
                    )
                    buf = []
                    start = idx + 1
                elif line.strip():
                    if not buf:
                        start = idx
                    buf.append(line)
            if buf:
                self.chunks.append(
                    DocChunk(
                        doc_id=f"doc:{version}:{fname}:L{start}-{len(lines)}",
                        topic=topic,
                        filename=fname,
                        version=version,
                        line_start=start,
                        line_end=len(lines),
                        text="\n".join(buf),
                    )
                )

    def check_version_drift(self, topics: List[str]) -> List[Dict[str, str]]:
        """Return drift notices for any cited topic where the latest doc pack differs."""
        current_ver = str(self.manifest.get("version") or "")
        latest_ver = str(self.latest_manifest.get("version") or LATEST_VERSION)
        if not current_ver or current_ver == latest_ver:
            return []

        cur_topics = self.manifest.get("topics") or {}
        lat_topics = self.latest_manifest.get("topics") or {}
        notices: List[Dict[str, str]] = []
        seen = set()
        for t in topics:
            if t in seen:
                continue
            seen.add(t)
            cur_info = cur_topics.get(t)
            lat_info = lat_topics.get(t)
            if cur_info and lat_info and cur_info.get("summary") != lat_info.get("summary"):
                notices.append(
                    {
                        "topic": t,
                        "installed_version": current_ver,
                        "latest_version": latest_ver,
                        "installed_behavior": str(cur_info.get("summary", "")),
                        "latest_behavior": str(lat_info.get("summary", "")),
                    }
                )
        return notices
