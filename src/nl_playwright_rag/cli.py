from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console

from .config import ConfigError, load_settings
from .pipeline.data_converter import convert_data
from .pipeline.ingest import ingest_project
from .pipeline.nl_extractor import extract_natural_language_flows
from .pipeline.orchestrator import run_all as run_all_pipeline
from .pipeline.playwright_generator import generate_playwright
from .pipeline.repair import repair_playwright
from .pipeline.strict_validator import validate_nl_flows, validate_playwright_project

app = typer.Typer(help="Selenium Java POM → Natural Language → Playwright TypeScript RAG migrator")
console = Console()


def settings_from_options(env_file: Optional[Path], offline: bool) :
    return load_settings(env_file=env_file, offline_override=True if offline else None)


@app.command("ingest")
def ingest_cmd(
    selenium_dir: Path = typer.Option(..., "--selenium-dir", help="Path to Selenium Java POM project"),
    workspace: Path = typer.Option(..., "--workspace", help="Workspace folder for chunks/vector store"),
    env_file: Optional[Path] = typer.Option(None, "--env-file", help="Optional .env path"),
    offline: bool = typer.Option(False, "--offline", help="Use deterministic offline embeddings for smoke test"),
):
    try:
        settings = settings_from_options(env_file, offline)
        manifest = ingest_project(selenium_dir, workspace, settings)
        console.print(manifest)
    except (ConfigError, Exception) as exc:
        console.print(f"[red]Ingest failed:[/red] {exc}")
        raise typer.Exit(code=1)


@app.command("extract-nl")
def extract_nl_cmd(
    workspace: Path = typer.Option(..., "--workspace", help="Workspace folder created by ingest"),
    env_file: Optional[Path] = typer.Option(None, "--env-file", help="Optional .env path"),
    offline: bool = typer.Option(False, "--offline", help="Use deterministic offline NL generation for smoke test"),
):
    try:
        settings = settings_from_options(env_file, offline)
        extract_natural_language_flows(workspace, settings)
    except (ConfigError, Exception) as exc:
        console.print(f"[red]NL extraction failed:[/red] {exc}")
        raise typer.Exit(code=1)


@app.command("convert-data")
def convert_data_cmd(
    workspace: Path = typer.Option(..., "--workspace", help="Workspace folder created by ingest"),
    output_dir: Path = typer.Option(..., "--output-dir", help="Generated Playwright project folder"),
):
    try:
        convert_data(workspace, output_dir)
    except Exception as exc:
        console.print(f"[red]Data conversion failed:[/red] {exc}")
        raise typer.Exit(code=1)


@app.command("generate-playwright")
def generate_playwright_cmd(
    workspace: Path = typer.Option(..., "--workspace", help="Workspace with NL flows"),
    output_dir: Path = typer.Option(..., "--output-dir", help="Generated Playwright project folder"),
    env_file: Optional[Path] = typer.Option(None, "--env-file", help="Optional .env path"),
    offline: bool = typer.Option(False, "--offline", help="Use deterministic offline Playwright generator"),
):
    try:
        settings = settings_from_options(env_file, offline)
        generate_playwright(workspace, output_dir, settings)
    except (ConfigError, Exception) as exc:
        console.print(f"[red]Playwright generation failed:[/red] {exc}")
        raise typer.Exit(code=1)


@app.command("repair-playwright")
def repair_playwright_cmd(
    workspace: Path = typer.Option(..., "--workspace", help="Workspace folder"),
    output_dir: Path = typer.Option(..., "--output-dir", help="Generated Playwright project folder"),
    env_file: Optional[Path] = typer.Option(None, "--env-file", help="Optional .env path"),
    offline: bool = typer.Option(False, "--offline", help="Do not call LLM repair"),
):
    try:
        settings = settings_from_options(env_file, offline)
        result = repair_playwright(workspace, output_dir, settings)
        console.print(result)
    except (ConfigError, Exception) as exc:
        console.print(f"[red]Repair failed:[/red] {exc}")
        raise typer.Exit(code=1)


@app.command("validate-strict")
def validate_strict_cmd(
    workspace: Path = typer.Option(..., "--workspace", help="Workspace folder"),
    output_dir: Path = typer.Option(..., "--output-dir", help="Generated Playwright project folder"),
):
    try:
        nl_report = validate_nl_flows(workspace, raise_on_error=False)
        pw_report = validate_playwright_project(workspace, output_dir, raise_on_error=False)
        console.print({"nl": nl_report, "playwright": pw_report})
        if nl_report.get("status") != "passed" or pw_report.get("status") != "passed":
            raise typer.Exit(code=1)
    except Exception as exc:
        console.print(f"[red]Strict validation failed:[/red] {exc}")
        raise typer.Exit(code=1)


@app.command("run-all")
def run_all_cmd(
    selenium_dir: Path = typer.Option(..., "--selenium-dir", help="Path to Selenium Java POM project"),
    workspace: Path = typer.Option(..., "--workspace", help="Workspace folder"),
    output_dir: Path = typer.Option(..., "--output-dir", help="Generated Playwright project folder"),
    env_file: Optional[Path] = typer.Option(None, "--env-file", help="Optional .env path"),
    offline: bool = typer.Option(False, "--offline", help="Use deterministic offline smoke-test mode"),
):
    try:
        settings = settings_from_options(env_file, offline)
        run_all_pipeline(selenium_dir, workspace, output_dir, settings)
    except (ConfigError, Exception) as exc:
        console.print(f"[red]Pipeline failed:[/red] {exc}")
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
