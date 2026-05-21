from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from rich.console import Console

from ..config import Settings, require_api_keys
from ..embeddings import EmbeddingClient
from ..llm import DeepSeekClient
from ..render.playwright_writer import deterministic_page_class_from_contract, deterministic_spec_from_contract, write_base_project
from ..templates.prompts import PLAYWRIGHT_SYSTEM_PROMPT
from ..utils.fs import ensure_dir, read_json, read_jsonl, write_json
from ..vector_store import LocalVectorStore
from .contract import contract_for_test, load_contract
from .data_converter import convert_data
from .strict_validator import StrictValidationError, validate_playwright_project

console = Console()


def generate_playwright(workspace: str | Path, output_dir: str | Path, settings: Settings) -> None:
    workspace = Path(workspace)
    output_dir = Path(output_dir)
    flows = load_flows(workspace)
    if not flows:
        raise RuntimeError("No NL flows found. Run extract-nl first.")

    contract = load_contract(workspace)
    write_base_project(output_dir)
    convert_data(workspace, output_dir)
    copy_functional_flows(workspace, output_dir)
    copy_source_map(workspace, output_dir)

    # Always create page objects from the strict page-file contract first.
    # LLM-generated files may improve these files later, but validation will block Selenium-flavored output.
    deterministic_generate_pages(contract, output_dir)

    if settings.offline_mode:
        deterministic_generate_specs(flows, contract, output_dir)
    else:
        llm_generate(workspace, output_dir, flows, contract, settings)
        ensure_contract_outputs(flows, contract, output_dir)

    try:
        report = validate_playwright_project(workspace, output_dir, raise_on_error=True)
        write_json(output_dir / "source-map" / "strict-playwright-validation-report.json", report)
    except StrictValidationError as exc:
        console.print(f"[yellow]{exc}[/yellow]")
        console.print("[yellow]Regenerating deterministic strict Playwright files and validating again.[/yellow]")
        deterministic_generate_pages(contract, output_dir)
        deterministic_generate_specs(flows, contract, output_dir)
        report = validate_playwright_project(workspace, output_dir, raise_on_error=True)
        write_json(output_dir / "source-map" / "strict-playwright-validation-report.json", report)

    console.print(f"[green]Strict Playwright framework generated:[/green] {output_dir}")


def load_flows(workspace: Path) -> list[dict[str, Any]]:
    idx = workspace / "nl_flows_index.json"
    if idx.exists():
        return read_json(idx).get("flows", [])
    flow_dir = workspace / "nl_flows"
    if not flow_dir.exists():
        return []
    return [read_json(p) for p in sorted(flow_dir.glob("*.json"))]


def copy_functional_flows(workspace: Path, output_dir: Path) -> None:
    src = workspace / "nl_flows"
    dst = ensure_dir(output_dir / "functional-flows")
    if not src.exists():
        return
    for p in src.iterdir():
        if p.is_file() and p.suffix.lower() in {".md", ".json"}:
            shutil.copy2(p, dst / p.name)


def copy_source_map(workspace: Path, output_dir: Path) -> None:
    dst = ensure_dir(output_dir / "source-map")
    for name in ["migration-contract.json", "migration-contract.md", "manifest.json"]:
        src = workspace / name
        if src.exists():
            shutil.copy2(src, dst / name)


def deterministic_generate_pages(contract: dict[str, Any], output_dir: Path) -> None:
    for page in contract.get("pages", []) or []:
        rel = page.get("targetFile")
        if not rel:
            continue
        path = output_dir / rel
        ensure_dir(path.parent)
        path.write_text(deterministic_page_class_from_contract(page), encoding="utf-8")


def deterministic_generate_specs(flows: list[dict[str, Any]], contract: dict[str, Any], output_dir: Path) -> None:
    for flow in flows:
        test_contract = contract_for_test(contract, flow.get("sourceTestClass"), flow.get("sourceMethod"), flow.get("id")) or {}
        rel = test_contract.get("targetSpec") or flow.get("targetPlaywrightSpec") or f"tests/{flow.get('id', 'Generated')}.spec.ts"
        path = output_dir / rel
        ensure_dir(path.parent)
        path.write_text(deterministic_spec_from_contract(flow, test_contract, contract), encoding="utf-8")


def ensure_contract_outputs(flows: list[dict[str, Any]], contract: dict[str, Any], output_dir: Path) -> None:
    for page in contract.get("pages", []) or []:
        rel = page.get("targetFile")
        if rel and not (output_dir / rel).exists():
            path = output_dir / rel
            ensure_dir(path.parent)
            path.write_text(deterministic_page_class_from_contract(page), encoding="utf-8")
    for flow in flows:
        test_contract = contract_for_test(contract, flow.get("sourceTestClass"), flow.get("sourceMethod"), flow.get("id")) or {}
        rel = test_contract.get("targetSpec") or flow.get("targetPlaywrightSpec")
        if rel and not (output_dir / rel).exists():
            path = output_dir / rel
            ensure_dir(path.parent)
            path.write_text(deterministic_spec_from_contract(flow, test_contract, contract), encoding="utf-8")


def llm_generate(workspace: Path, output_dir: Path, flows: list[dict[str, Any]], contract: dict[str, Any], settings: Settings) -> None:
    require_api_keys(settings, need_chat=True, need_embeddings=True)
    embedder = EmbeddingClient(settings)
    store = LocalVectorStore(workspace / "vector_store.json")
    llm = DeepSeekClient(settings)

    for flow in flows:
        test_contract = contract_for_test(contract, flow.get("sourceTestClass"), flow.get("sourceMethod"), flow.get("id")) or {}
        query = json.dumps({"flow": flow, "contract": test_contract}, ensure_ascii=False)[:5000]
        hits = store.search(query, embedder, top_k=settings.rag_top_k)
        context = "\n\n".join(
            f"[kind={h.chunk.get('kind')} file={h.chunk.get('file')} class={h.chunk.get('className')} method={h.chunk.get('methodName')}]\n"
            f"summary={h.chunk.get('summary')}\nmetadata={h.chunk.get('metadata')}\ntext={str(h.chunk.get('text'))[:3000]}"
            for h in hits
        )
        user_prompt = f"""
Generate Playwright TypeScript files for this natural-language functional flow.

STRICT GLOBAL CONTRACT:
{json.dumps(contract, indent=2, ensure_ascii=False)[:12000]}

STRICT CONTRACT FOR THIS FLOW:
{json.dumps(test_contract, indent=2, ensure_ascii=False)}

FLOW JSON:
{json.dumps(flow, indent=2, ensure_ascii=False)}

RAG SOURCE EVIDENCE:
{context}

Existing project conventions:
- Page files must go under src/pages/*.ts and target paths must match the contract.
- Tests must go under tests/*.spec.ts and target paths must match the contract.
- Test data helper is src/fixtures/testData.ts with getTestData() and getBaseUrl().
- Semantic helper is src/support/semanticActions.ts.
- Keep generated code simple, type-safe, and Playwright-native.
""".strip()
        console.print(f"[bold]Generating strict Playwright files from NL flow:[/bold] {flow.get('id')}")
        try:
            result = llm.chat_json(PLAYWRIGHT_SYSTEM_PROMPT, user_prompt)
            files = result.get("files", [])
            if not isinstance(files, list) or not files:
                raise ValueError("LLM returned no files")
            for item in files:
                rel = str(item.get("path", "")).strip().replace("\\", "/")
                content = str(item.get("content", ""))
                if not rel or not content:
                    continue
                if not is_allowed_contract_path(rel, flow, test_contract, contract):
                    console.print(f"[yellow]Skipping non-contract file path from LLM:[/yellow] {rel}")
                    continue
                if contains_selenium_flavor(content):
                    console.print(f"[yellow]Skipping Selenium-flavored LLM output:[/yellow] {rel}")
                    continue
                path = output_dir / rel
                ensure_dir(path.parent)
                path.write_text(content, encoding="utf-8")
        except Exception as exc:
            console.print(f"[yellow]LLM generation failed for {flow.get('id')}: {exc}. Using deterministic strict file for this flow.[/yellow]")
            rel = test_contract.get("targetSpec") or flow.get("targetPlaywrightSpec") or f"tests/{flow.get('id', 'Generated')}.spec.ts"
            path = output_dir / rel
            ensure_dir(path.parent)
            path.write_text(deterministic_spec_from_contract(flow, test_contract, contract), encoding="utf-8")


def is_allowed_contract_path(rel: str, flow: dict[str, Any], test_contract: dict[str, Any], contract: dict[str, Any]) -> bool:
    if rel.startswith("/") or ".." in Path(rel).parts:
        return False
    allowed = {str(p.get("targetFile")) for p in contract.get("pages", []) or [] if p.get("targetFile")}
    if test_contract.get("targetSpec"):
        allowed.add(str(test_contract.get("targetSpec")))
    if flow.get("targetPlaywrightSpec"):
        allowed.add(str(flow.get("targetPlaywrightSpec")))
    return rel in allowed


def contains_selenium_flavor(content: str) -> bool:
    lower = content.lower()
    forbidden = ["selenium", "webdriver", "webelement", "pagefactory", "@findby", "testng", "org.openqa", "driver.", "by."]
    return any(token in lower for token in forbidden)
