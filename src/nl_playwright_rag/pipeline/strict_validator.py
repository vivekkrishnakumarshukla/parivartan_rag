from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..utils.fs import read_json, write_json
from .contract import load_contract


class StrictValidationError(RuntimeError):
    pass


FORBIDDEN_TS_PATTERNS: list[tuple[str, str]] = [
    (r"selenium", "Selenium wording/API must not exist in generated TypeScript"),
    (r"webdriver", "WebDriver API must not exist in generated TypeScript"),
    (r"webelement", "WebElement API must not exist in generated TypeScript"),
    (r"pagefactory", "PageFactory API must not exist in generated TypeScript"),
    (r"@findby", "@FindBy annotations must not exist in generated TypeScript"),
    (r"testng", "TestNG wording/API must not exist in generated TypeScript"),
    (r"org\.openqa", "Java Selenium imports must not exist in generated TypeScript"),
    (r"import\s+.*java", "Java imports must not exist in generated TypeScript"),
    (r"\bdriver\s*\.", "driver.* calls must not exist in generated TypeScript"),
    (r"\bBy\s*\.", "Selenium By.* calls must not exist in generated TypeScript"),
]


def validate_nl_flows(workspace: str | Path, *, raise_on_error: bool = True) -> dict[str, Any]:
    workspace = Path(workspace)
    contract = load_contract(workspace)
    idx_path = workspace / "nl_flows_index.json"
    if not idx_path.exists():
        raise StrictValidationError(f"Missing NL flow index: {idx_path}")
    flows = read_json(idx_path).get("flows", [])

    expected_ids = {t.get("id") for t in contract.get("tests", [])}
    actual_ids = {f.get("id") for f in flows}
    errors: list[str] = []

    if expected_ids != actual_ids:
        missing = sorted(expected_ids - actual_ids)
        extra = sorted(actual_ids - expected_ids)
        if missing:
            errors.append(f"Missing NL flow(s) for source test(s): {missing}")
        if extra:
            errors.append(f"Unexpected NL flow(s) not mapped to Java @Test methods: {extra}")

    for flow in flows:
        if not isinstance(flow.get("steps"), list) or not flow.get("steps"):
            errors.append(f"NL flow {flow.get('id')} has no steps")
        mapping = flow.get("oneToOneMapping", {})
        if mapping.get("targetPlaywrightSpec") is None:
            errors.append(f"NL flow {flow.get('id')} is missing oneToOneMapping.targetPlaywrightSpec")

    report = {
        "stage": "nl_flows",
        "expectedFlowCount": len(expected_ids),
        "actualFlowCount": len(actual_ids),
        "errors": errors,
        "status": "passed" if not errors else "failed",
    }
    write_json(workspace / "strict-nl-validation-report.json", report)
    if errors and raise_on_error:
        raise StrictValidationError("Strict NL validation failed:\n- " + "\n- ".join(errors))
    return report


def validate_playwright_project(workspace: str | Path, output_dir: str | Path, *, raise_on_error: bool = True) -> dict[str, Any]:
    workspace = Path(workspace)
    output_dir = Path(output_dir)
    contract = load_contract(workspace)
    errors: list[str] = []

    for page in contract.get("pages", []) or []:
        rel = page.get("targetFile")
        if not rel or not (output_dir / rel).exists():
            errors.append(f"Missing Playwright page file: {rel}")
            continue
        text = (output_dir / rel).read_text(encoding="utf-8", errors="ignore")
        for method in page.get("sourceMethods", []) or []:
            target = re.escape(str(method.get("targetName") or ""))
            if target and not re.search(rf"async\s+{target}\s*\(", text):
                errors.append(f"Missing Playwright page method {page.get('targetClass')}.{method.get('targetName')} in {rel}")

    for test in contract.get("tests", []) or []:
        rel = test.get("targetSpec")
        if not rel or not (output_dir / rel).exists():
            errors.append(f"Missing Playwright spec file: {rel}")
            continue
        text = (output_dir / rel).read_text(encoding="utf-8", errors="ignore")
        if str(test.get("id")) not in text and str(test.get("sourceMethod")) not in text:
            errors.append(f"Spec {rel} does not clearly map back to source test id/method")

    for path in sorted(output_dir.rglob("*.ts")):
        text = path.read_text(encoding="utf-8", errors="ignore")
        lower = text.lower()
        for pattern, message in FORBIDDEN_TS_PATTERNS:
            if re.search(pattern, lower, flags=re.I):
                errors.append(f"{path.relative_to(output_dir)}: {message}")
                break

    report = {
        "stage": "playwright_project",
        "expectedPageFiles": len(contract.get("pages", []) or []),
        "expectedSpecFiles": len(contract.get("tests", []) or []),
        "errors": errors,
        "status": "passed" if not errors else "failed",
    }
    write_json(workspace / "strict-playwright-validation-report.json", report)
    if errors and raise_on_error:
        raise StrictValidationError("Strict Playwright validation failed:\n- " + "\n- ".join(errors[:50]))
    return report
