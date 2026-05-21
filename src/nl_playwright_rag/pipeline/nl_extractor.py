from __future__ import annotations

from pathlib import Path
from typing import Any

from rich.console import Console

from ..config import Settings, require_api_keys
from ..embeddings import EmbeddingClient
from ..llm import DeepSeekClient
from ..templates.prompts import NL_SYSTEM_PROMPT
from ..utils.fs import ensure_dir, read_jsonl, safe_name, write_json
from ..vector_store import LocalVectorStore
from .contract import contract_for_test, load_contract
from .strict_validator import validate_nl_flows

console = Console()


def extract_natural_language_flows(workspace: str | Path, settings: Settings) -> list[dict[str, Any]]:
    workspace = Path(workspace)
    chunks = read_jsonl(workspace / "chunks.jsonl")
    if not chunks:
        raise FileNotFoundError(f"No chunks found. Run ingest first: {workspace / 'chunks.jsonl'}")

    test_chunks = [c for c in chunks if c.get("kind") == "test_method"]
    if not test_chunks:
        raise RuntimeError("No TestNG @Test methods detected. Check project structure or parser output.")

    contract = load_contract(workspace)
    require_api_keys(settings, need_chat=True, need_embeddings=True)
    embedder = EmbeddingClient(settings)
    store = LocalVectorStore(workspace / "vector_store.json")
    llm = DeepSeekClient(settings)
    out_dir = ensure_dir(workspace / "nl_flows")

    flows: list[dict[str, Any]] = []
    for test in sorted(test_chunks, key=lambda x: (x.get("file") or "", x.get("className") or "", x.get("methodName") or "")):
        query = build_query_for_test(test)
        hits = store.search(query, embedder, top_k=settings.rag_top_k)
        context = format_context(hits)
        test_contract = contract_for_test(contract, test.get("className"), test.get("methodName")) or {}
        user_prompt = f"""
Convert this Selenium Java TestNG test into a natural-language functional test flow.

STRICT ONE-TO-ONE MAPPING CONTRACT FOR THIS TEST:
{test_contract}

sourceFile: {test.get('file')}
className: {test.get('className')}
methodName: {test.get('methodName')}
annotations: {test.get('annotations')}
summary: {test.get('summary')}
methodCalls: {test.get('metadata', {}).get('calls', [])}

TEST METHOD SOURCE:
```java
{test.get('text')}
```

RETRIEVED PAGE/DATA CONTEXT:
{context}
""".strip()
        console.print(f"[bold]Generating strict NL flow:[/bold] {test.get('className')}.{test.get('methodName')}")
        flow = llm.chat_json(NL_SYSTEM_PROMPT, user_prompt)
        flow = normalize_flow(flow, test, test_contract, contract)
        flows.append(flow)
        name = safe_name(flow["id"], "Flow")
        write_json(out_dir / f"{name}.json", flow)
        (out_dir / f"{name}.md").write_text(flow_to_markdown(flow), encoding="utf-8")

    write_json(workspace / "nl_flows_index.json", {"flows": flows})
    validate_nl_flows(workspace, raise_on_error=True)
    console.print(f"[green]Generated and validated {len(flows)} strict functional flow(s).[/green]")
    return flows


def normalize_flow(flow: dict[str, Any], test: dict[str, Any], test_contract: dict[str, Any], contract: dict[str, Any]) -> dict[str, Any]:
    """Force the LLM output to obey the strict one-to-one mapping contract."""
    source_class = str(test.get("className") or "GeneratedTest")
    source_method = str(test.get("methodName") or "generatedTest")
    flow_id = test_contract.get("id") or f"{safe_name(source_class, 'GeneratedTest')}_{source_method}"
    flow["id"] = flow_id
    flow["sourceTestClass"] = source_class
    flow["sourceMethod"] = source_method
    flow["sourceFile"] = test.get("file")
    flow["targetPlaywrightSpec"] = test_contract.get("targetSpec")
    flow["strictMode"] = True
    flow["oneToOneMapping"] = {
        "sourceTestFile": test.get("file"),
        "sourceTestClass": source_class,
        "sourceTestMethod": source_method,
        "targetNaturalLanguageFlow": f"workspace/nl_flows/{safe_name(flow_id, 'Flow')}.json",
        "targetPlaywrightSpec": test_contract.get("targetSpec"),
        "rule": "one Java @Test method -> one NL flow -> one Playwright spec",
    }

    if not flow.get("title"):
        flow["title"] = test_contract.get("targetTestTitle") or source_method
    if not flow.get("summary"):
        flow["summary"] = f"Functional behavior covered by source test {source_class}.{source_method}."

    existing_page_functions = flow.get("pageFunctions") if isinstance(flow.get("pageFunctions"), list) else []
    seen = {(str(p.get("page")), str(p.get("function"))) for p in existing_page_functions if isinstance(p, dict)}
    for called in test_contract.get("calledPageMethods", []) or []:
        key = (str(called.get("targetPage")), str(called.get("targetMethod")))
        if key not in seen:
            existing_page_functions.append({
                "page": called.get("targetPage"),
                "function": called.get("targetMethod"),
                "sourcePage": called.get("sourcePage"),
                "sourceFunction": called.get("sourceMethod"),
                "purpose": "Business action called by the source test and preserved in the Playwright page object.",
                "targetFile": called.get("targetFile"),
            })
            seen.add(key)
    flow["pageFunctions"] = existing_page_functions

    steps = flow.get("steps") if isinstance(flow.get("steps"), list) else []
    normalized_steps: list[dict[str, Any]] = []
    for i, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            continue
        step["step"] = int(step.get("step") or i)
        step.setdefault("page", infer_page(existing_page_functions))
        step.setdefault("function", infer_function(existing_page_functions))
        step.setdefault("action", f"Perform step {i} from source test {source_method}.")
        step.setdefault("expected", "The step completes successfully.")
        normalized_steps.append(step)

    if not normalized_steps:
        normalized_steps = [
            {"step": 1, "page": "ApplicationPage", "function": "open", "action": "Open the application under test.", "data": "BASE_URL", "expected": "The application is displayed."},
        ]
    flow["steps"] = normalized_steps
    flow.setdefault("assertions", [])
    flow.setdefault("tags", [])
    flow.setdefault("evidenceGaps", [])
    flow["sourceContractVersion"] = contract.get("version")
    return flow


def infer_page(page_functions: list[dict[str, Any]]) -> str:
    return str(page_functions[0].get("page") or "ApplicationPage") if page_functions else "ApplicationPage"


def infer_function(page_functions: list[dict[str, Any]]) -> str:
    return str(page_functions[0].get("function") or "performAction") if page_functions else "performAction"


def build_query_for_test(test: dict[str, Any]) -> str:
    return "\n".join([
        str(test.get("className", "")),
        str(test.get("methodName", "")),
        str(test.get("summary", "")),
        " ".join(str(c) for c in test.get("metadata", {}).get("calls", [])),
        str(test.get("text", ""))[:3000],
    ])


def format_context(hits) -> str:
    parts: list[str] = []
    for i, h in enumerate(hits, start=1):
        c = h.chunk
        parts.append(f"""
[Context {i} | score={h.score:.3f} | kind={c.get('kind')} | file={c.get('file')} | class={c.get('className')} | method={c.get('methodName')}]
Summary: {c.get('summary')}
Metadata: {c.get('metadata')}
Text:
{str(c.get('text', ''))[:5000]}
""".strip())
    return "\n\n".join(parts)


def flow_to_markdown(flow: dict[str, Any]) -> str:
    lines = [f"# {flow.get('title') or flow.get('id')}", ""]
    lines.append(f"**Source:** `{flow.get('sourceTestClass')}.{flow.get('sourceMethod')}`")
    lines.append(f"**Target:** `{flow.get('targetPlaywrightSpec', '')}`")
    lines.append("")
    if flow.get("summary"):
        lines.append(flow["summary"])
        lines.append("")
    lines.append("## One-to-one mapping")
    mapping = flow.get("oneToOneMapping", {})
    for key, value in mapping.items():
        lines.append(f"- **{key}:** `{value}`")
    lines.append("")
    if flow.get("pageFunctions"):
        lines.append("## Source page functions used")
        for pf in flow["pageFunctions"]:
            lines.append(f"- `{pf.get('sourcePage')}.{pf.get('sourceFunction')}` → `{pf.get('page')}.{pf.get('function')}`")
        lines.append("")
    lines.append("## Steps")
    lines.append("")
    for step in flow.get("steps", []):
        lines.append(f"{step.get('step')}. **{step.get('action')}**")
        lines.append(f"   - Page: `{step.get('page', '')}`")
        lines.append(f"   - Function: `{step.get('function', '')}`")
        if step.get("data"):
            lines.append(f"   - Data: `{step.get('data')}`")
        lines.append(f"   - Expected: {step.get('expected', '')}")
    if flow.get("assertions"):
        lines.append("")
        lines.append("## Assertions")
        for a in flow["assertions"]:
            lines.append(f"- {a}")
    if flow.get("evidenceGaps"):
        lines.append("")
        lines.append("## Evidence gaps")
        for g in flow["evidenceGaps"]:
            lines.append(f"- {g}")
    lines.append("")
    return "\n".join(lines)
