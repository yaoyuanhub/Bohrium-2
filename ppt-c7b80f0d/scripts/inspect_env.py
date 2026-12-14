#!/usr/bin/env python3
"""Inspect availability and versions of the local presentation and PDF tools."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path

PY_PACKAGES = list(zip(("python-pptx", "pymupdf", "pdfplumber", "pypdf", "Pillow"),
                       ("pptx", "fitz", "pdfplumber", "pypdf", "PIL")))
CLI_TOOLS = ["soffice", "libreoffice", "pdftoppm", "pdftotext"]


def check_python_pkg(dist_name: str, import_name: str) -> dict:
    try:
        __import__(import_name)
    except ImportError:
        return dict(available=False, version=None)
    try:
        release = importlib.metadata.version(dist_name)
    except Exception:
        release = "installed (unknown version)"
    return dict(available=True, version=release)


def check_cli_tool(cmd: str) -> dict:
    location = shutil.which(cmd)
    if not location:
        return dict(available=False, path=None, version=None)
    try:
        reply = subprocess.run([cmd, "--version"], capture_output=True, text=True, timeout=5)
        lines = (reply.stdout or reply.stderr).strip().splitlines()
        release = lines[0][:120] if lines else None
    except Exception:
        release = "available"
    return dict(available=True, path=location, version=release)


def main() -> int:
    parser = argparse.ArgumentParser(description="探测当前环境的 PPT/PDF 处理工具链可用性")
    parser.add_argument("-o", "--output", help="保存 JSON 报告路径（可选）")
    options = parser.parse_args()
    snapshot = dict(python_version=platform.python_version(), platform=platform.platform(),
                    python_packages={name: check_python_pkg(name, module) for name, module in PY_PACKAGES},
                    cli_tools={name: check_cli_tool(name) for name in CLI_TOOLS})
    content = json.dumps(snapshot, indent=2, ensure_ascii=False)
    if options.output:
        destination = Path(options.output)
        destination.parent.mkdir(exist_ok=True, parents=True)
        destination.write_text(content + "\n", encoding="utf-8")
        print(f"[PASS] 环境探针报告已写入: {destination}")
    else:
        print(content)
    return 0


if __name__ == "__main__":
    sys.exit(main())
