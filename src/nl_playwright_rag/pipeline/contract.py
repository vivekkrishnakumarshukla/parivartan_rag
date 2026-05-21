from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..utils.fs import read_json, read_jsonl, safe_name, write_json


class ContractError(RuntimeError):
    pass


def build_migration_contract(workspace: str | Path) -> dict[str, Any]:
    """Build the strict source-to-target migration contract.

    The contract is the guardrail for the complete pipeline:
    - every Java @Test method must become exactly one NL flow and one Playwright spec
    - every Java Page Object class/file must become exactly one Playwright page file
    - every Java Page Object method should appear as a Playwright page class method
    """
    workspace = Path(workspace)
    chunks = read_jsonl(workspace / "chunks.jsonl")
    if not chunks:
        raise FileNotFoundError(f"No chunks found at {workspace / 'chunks.jsonl'}")

    page_files = [c for c in chunks if c.get("kind") == "page_file"]
    page_methods = [c for c in chunks if c.get("kind") == "page_method"]
    test_methods = [c for c in chunks if c.get("kind") == "test_method"]
    data_providers = [c for c in chunks if c.get("kind") == "data_provider_method"]
    yaml_files = [c for c in chunks if c.get("kind") == "yaml_data_file"]

    pages: list[dict[str, Any]] = []
    for page in sorted(page_files, key=lambda x: (x.get("file") or "", x.get("className") or "")):
        class_name = safe_name(str(page.get("className") or Path(page.get("file", "Page")).stem), "ApplicationPage")
        if not class_name.endswith("Page"):
            class_name += "Page"
        methods = [m for m in page_methods if m.get("file") == page.get("file")]
        locators = page.get("metadata", {}).get("locators", []) or []
        pages.append({
            "sourceFile": page.get("file"),
            "sourceClass": page.get("className"),
            "targetClass": class_name,
            "targetFile": f"src/pages/{class_name}.ts",
            "methodCount": len(methods),
            "locatorCount": len(locators),
            "sourceMethods": [
                {
                    "sourceName": m.get("methodName"),
                    "targetName": to_ts_method_name(str(m.get("methodName") or "performAction")),
                    "signature": m.get("metadata", {}).get("signature"),
                    "calls": m.get("metadata", {}).get("calls", []),
                    "locatorsUsed": m.get("metadata", {}).get("locatorsUsed", []),
                    "summary": m.get("summary"),
                }
                for m in sorted(methods, key=lambda x: str(x.get("methodName") or ""))
            ],
            "locators": locators,
        })

    tests: list[dict[str, Any]] = []
    for test in sorted(test_methods, key=lambda x: (x.get("file") or "", x.get("className") or "", x.get("methodName") or "")):
        class_name = safe_name(str(test.get("className") or "GeneratedTest"), "GeneratedTest")
        method_name = to_ts_method_name(str(test.get("methodName") or "generatedTest"))
        id_ = f"{class_name}_{method_name}"
        calls = test.get("metadata", {}).get("calls", []) or []
        called_page_methods = find_called_page_methods(calls, pages)
        tests.append({
            "id": id_,
            "sourceFile": test.get("file"),
            "sourceClass": test.get("className"),
            "sourceMethod": test.get("methodName"),
            "targetSpec": f"tests/{id_}.spec.ts",
            "targetTestTitle": human_title(str(test.get("methodName") or id_)),
            "annotations": test.get("annotations", []),
            "dataProviders": detect_data_providers(test),
            "calls": calls,
            "calledPageMethods": called_page_methods,
        })

    contract = {
        "version": "2.0-strict-one-to-one",
        "rules": [
            "One Java @Test method maps to exactly one natural-language flow and exactly one Playwright .spec.ts file.",
            "One Java Page Object file/class maps to exactly one Playwright TypeScript page class file.",
            "Java page method names are preserved as Playwright page action method names where possible.",
            "Generated Playwright code must not contain Selenium, TestNG, Java, WebDriver, WebElement, PageFactory, or @FindBy API flavor.",
            "Generated Playwright code must use Playwright-native locators/helpers and fixture-based YAML/JSON data access.",
        ],
        "pages": pages,
        "tests": tests,
        "dataProviders": [
            {"sourceFile": d.get("file"), "sourceClass": d.get("className"), "sourceMethod": d.get("methodName"), "annotations": d.get("annotations", [])}
            for d in data_providers
        ],
        "yamlFiles": [{"sourceFile": y.get("file"), "summary": y.get("summary")} for y in yaml_files],
        "counts": {
            "pageFiles": len(pages),
            "pageMethods": len(page_methods),
            "testMethods": len(tests),
            "dataProviders": len(data_providers),
            "yamlFiles": len(yaml_files),
        },
    }
    write_json(workspace / "migration-contract.json", contract)
    write_contract_markdown(workspace / "migration-contract.md", contract)
    return contract


def load_contract(workspace: str | Path) -> dict[str, Any]:
    path = Path(workspace) / "migration-contract.json"
    if not path.exists():
        return build_migration_contract(workspace)
    return read_json(path)


def detect_data_providers(test: dict[str, Any]) -> list[str]:
    providers: list[str] = []
    for ann in test.get("annotations", []) or []:
        providers.extend(re.findall(r"dataProvider\s*=\s*\"([^\"]+)\"", str(ann)))
        providers.extend(re.findall(r"dataProvider\s*=\s*'([^']+)'", str(ann)))
    return sorted(set(providers))


def find_called_page_methods(calls: list[str], pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # Preserve the business sequence from the source test method call order.
    unique: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for call in [str(c) for c in calls]:
        for page in pages:
            for method in page.get("sourceMethods", []) or []:
                source = str(method.get("sourceName") or "")
                target = str(method.get("targetName") or "")
                if call not in {source, target}:
                    continue
                key = (str(page.get("targetClass")), target)
                if key in seen:
                    continue
                unique.append({
                    "sourcePage": page.get("sourceClass"),
                    "targetPage": page.get("targetClass"),
                    "sourceMethod": source,
                    "targetMethod": target,
                    "targetFile": page.get("targetFile"),
                })
                seen.add(key)
    return unique


def contract_for_test(contract: dict[str, Any], source_class: str | None, source_method: str | None, flow_id: str | None = None) -> dict[str, Any] | None:
    for test in contract.get("tests", []) or []:
        if flow_id and test.get("id") == flow_id:
            return test
        if test.get("sourceClass") == source_class and test.get("sourceMethod") == source_method:
            return test
    return None


def to_ts_method_name(value: str) -> str:
    value = value.strip() or "performAction"
    cleaned = re.sub(r"[^A-Za-z0-9_$]", "_", value)
    if not re.match(r"^[A-Za-z_$]", cleaned):
        cleaned = f"method_{cleaned}"
    return cleaned[:1].lower() + cleaned[1:]


def human_title(value: str) -> str:
    text = re.sub(r"[_\-]+", " ", value)
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return " ".join(text.split()).strip().capitalize() or value


def write_contract_markdown(path: Path, contract: dict[str, Any]) -> None:
    lines = ["# Strict Migration Contract", ""]
    lines.append("This file is generated during ingest and is used as the source-to-target guardrail.")
    lines.append("")
    lines.append("## Required rules")
    for rule in contract.get("rules", []):
        lines.append(f"- {rule}")
    lines.append("")
    lines.append("## Page mappings")
    for page in contract.get("pages", []):
        lines.append(f"- `{page.get('sourceFile')}` / `{page.get('sourceClass')}` → `{page.get('targetFile')}` / `{page.get('targetClass')}`")
        for method in page.get("sourceMethods", []):
            lines.append(f"  - `{method.get('sourceName')}` → `{method.get('targetName')}`")
    lines.append("")
    lines.append("## Test mappings")
    for test in contract.get("tests", []):
        lines.append(f"- `{test.get('sourceFile')}` / `{test.get('sourceClass')}.{test.get('sourceMethod')}` → `{test.get('targetSpec')}`")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
