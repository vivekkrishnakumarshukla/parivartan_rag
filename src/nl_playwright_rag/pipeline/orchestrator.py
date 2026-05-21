from __future__ import annotations

from pathlib import Path

from ..config import Settings
from .ingest import ingest_project
from .nl_extractor import extract_natural_language_flows
from .playwright_generator import generate_playwright


def run_all(selenium_dir: str | Path, workspace: str | Path, output_dir: str | Path, settings: Settings) -> None:
    ingest_project(selenium_dir, workspace, settings)
    extract_natural_language_flows(workspace, settings)
    generate_playwright(workspace, output_dir, settings)
