from __future__ import annotations

from pathlib import Path
from typing import Any

from ..utils.fs import camel_name, ensure_dir, safe_name


def write_base_project(output_dir: str | Path) -> None:
    out = ensure_dir(output_dir)
    (out / "package.json").write_text(package_json(), encoding="utf-8")
    (out / "tsconfig.json").write_text(tsconfig_json(), encoding="utf-8")
    (out / "playwright.config.ts").write_text(playwright_config(), encoding="utf-8")
    (out / ".env.example").write_text("BASE_URL=https://example.com\n", encoding="utf-8")
    ensure_dir(out / "src" / "pages")
    ensure_dir(out / "src" / "fixtures")
    ensure_dir(out / "src" / "support")
    ensure_dir(out / "tests")
    ensure_dir(out / "functional-flows")
    ensure_dir(out / "source-map")
    write_semantic_actions(out / "src" / "support" / "semanticActions.ts")


def package_json() -> str:
    return """
{
  "name": "generated-playwright-from-nl",
  "version": "1.0.0",
  "private": true,
  "scripts": {
    "test": "playwright test",
    "test:headed": "playwright test --headed",
    "ui": "playwright test --ui",
    "typecheck": "tsc --noEmit"
  },
  "devDependencies": {
    "@playwright/test": "^1.52.0",
    "@types/node": "^22.0.0",
    "typescript": "^5.5.0"
  },
  "dependencies": {
    "dotenv": "^16.4.5",
    "yaml": "^2.4.5"
  }
}
""".lstrip()


def tsconfig_json() -> str:
    return """
{
  "compilerOptions": {
    "target": "ES2022",
    "module": "CommonJS",
    "moduleResolution": "Node",
    "strict": true,
    "esModuleInterop": true,
    "skipLibCheck": true,
    "forceConsistentCasingInFileNames": true,
    "resolveJsonModule": true,
    "types": ["node", "@playwright/test"]
  },
  "include": ["src/**/*.ts", "tests/**/*.ts", "playwright.config.ts"]
}
""".lstrip()


def playwright_config() -> str:
    return """
import { defineConfig, devices } from '@playwright/test';
import dotenv from 'dotenv';

dotenv.config();

export default defineConfig({
  testDir: './tests',
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  reporter: [['html'], ['list']],
  use: {
    baseURL: process.env.BASE_URL || 'http://localhost:3000',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure'
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } }
  ]
});
""".lstrip()


def write_semantic_actions(path: Path) -> None:
    path.write_text("""
import { expect, Locator, Page } from '@playwright/test';

export type DataRecord = Record<string, unknown>;

export async function firstVisible(candidates: Locator[], description: string): Promise<Locator> {
  const errors: string[] = [];
  for (const candidate of candidates) {
    try {
      const first = candidate.first();
      if (await first.isVisible({ timeout: 1500 })) {
        return first;
      }
    } catch (error) {
      errors.push(String(error));
    }
  }
  throw new Error(`Unable to find visible element for ${description}. Candidate errors: ${errors.slice(0, 3).join(' | ')}`);
}

export function wordsToTestId(text: string): string {
  return text.trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
}

export async function clickByName(page: Page, name: string): Promise<void> {
  const pattern = new RegExp(escapeRegExp(name), 'i');
  const locator = await firstVisible([
    page.getByRole('button', { name: pattern }),
    page.getByRole('link', { name: pattern }),
    page.getByTestId(wordsToTestId(name)),
    page.getByText(pattern),
    page.locator(`[aria-label*=\"${cssEscape(name)}\" i]`),
  ], `click target \"${name}\"`);
  await locator.click();
}

export async function fillByName(page: Page, name: string, value: string): Promise<void> {
  const pattern = new RegExp(escapeRegExp(name), 'i');
  const locator = await firstVisible([
    page.getByLabel(pattern),
    page.getByPlaceholder(pattern),
    page.getByTestId(wordsToTestId(name)),
    page.locator(`input[name*=\"${cssEscape(name)}\" i]`),
    page.locator(`textarea[name*=\"${cssEscape(name)}\" i]`),
  ], `input field \"${name}\"`);
  await locator.fill(value);
}

export async function expectTextVisible(page: Page, text: string): Promise<void> {
  await expect(page.getByText(new RegExp(escapeRegExp(text), 'i')).first()).toBeVisible();
}

export async function expectUrlContains(page: Page, value: string): Promise<void> {
  await expect(page).toHaveURL(new RegExp(escapeRegExp(value), 'i'));
}

export function normalizeRecord(input?: unknown): DataRecord {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return {};
  return input as DataRecord;
}

export function pickText(record: DataRecord, keys: string[], fallback = ''): string {
  for (const key of keys) {
    const value = readPath(record, key);
    if (value !== undefined && value !== null && String(value).length > 0) return String(value);
  }
  return fallback;
}

export function describeAction(methodName: string): string {
  return methodName
    .replace(/[_-]+/g, ' ')
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .trim();
}

function readPath(record: DataRecord, path: string): unknown {
  return path.split('.').reduce<unknown>((current, part) => {
    if (current && typeof current === 'object' && part in current) {
      return (current as DataRecord)[part];
    }
    return undefined;
  }, record);
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\\]\\]/g, '\\$&');
}

function cssEscape(value: string): string {
  return value.replace(/\"/g, '\\\"');
}
""".lstrip(), encoding="utf-8")


def deterministic_page_class_from_contract(page_contract: dict[str, Any]) -> str:
    cls = str(page_contract.get("targetClass") or safe_name(page_contract.get("sourceClass") or "ApplicationPage", "ApplicationPage"))
    if not cls.endswith("Page"):
        cls += "Page"

    source_methods = page_contract.get("sourceMethods", []) or []
    method_names: list[str] = []
    for method in source_methods:
        name = str(method.get("targetName") or method.get("sourceName") or "performAction")
        if name not in method_names and name != "constructor":
            method_names.append(name)
    if "open" not in method_names:
        method_names.insert(0, "open")
    if "performAction" not in method_names:
        method_names.append("performAction")

    methods = []
    for method_name in method_names:
        methods.append(render_page_method(method_name))

    return f"""import {{ Page }} from '@playwright/test';
import {{ clickByName, describeAction, expectTextVisible, fillByName, normalizeRecord, pickText }} from '../support/semanticActions';

export class {cls} {{
  constructor(private readonly page: Page) {{}}
{''.join(methods)}
}}
"""


def render_page_method(method_name: str) -> str:
    lower = method_name.lower()
    label = humanize(method_name)
    if method_name == "open" or any(word in lower for word in ["open", "launch", "navigate", "goto"]):
        return """
  async open(url: string): Promise<void> {
    await this.page.goto(url);
    await this.page.waitForLoadState('domcontentloaded');
  }
"""
    if any(word in lower for word in ["login", "signin", "signIn".lower()]):
        return f"""
  async {method_name}(input?: unknown): Promise<void> {{
    const data = normalizeRecord(input);
    const username = pickText(data, ['username', 'userName', 'email', 'login.username', 'login.userName']);
    const password = pickText(data, ['password', 'pwd', 'login.password']);
    if (username) await fillByName(this.page, 'username', username);
    if (password) await fillByName(this.page, 'password', password);
    await clickByName(this.page, 'login');
  }}
"""
    if any(word in lower for word in ["fill", "enter", "type", "input", "set"]):
        return f"""
  async {method_name}(input?: unknown): Promise<void> {{
    const data = normalizeRecord(input);
    const value = pickText(data, ['value', '{method_name}', 'text', 'name', 'search']);
    await fillByName(this.page, '{escape_single(label)}', value);
  }}
"""
    if any(word in lower for word in ["click", "submit", "select", "choose", "add", "remove", "logout", "continue", "next", "save"]):
        return f"""
  async {method_name}(input?: unknown): Promise<void> {{
    const data = normalizeRecord(input);
    const actionName = pickText(data, ['actionName', 'button', 'link'], '{escape_single(label)}');
    await clickByName(this.page, actionName || '{escape_single(label)}');
  }}
"""
    if any(word in lower for word in ["verify", "assert", "check", "validate", "should", "isdisplayed", "displayed", "title", "message", "count", "error", "success"]):
        return f"""
  async {method_name}(expectedText = '{escape_single(label)}'): Promise<void> {{
    await expectTextVisible(this.page, expectedText);
  }}
"""
    return f"""
  async {method_name}(input?: unknown): Promise<void> {{
    const data = normalizeRecord(input);
    const actionName = pickText(data, ['actionName'], describeAction('{escape_single(method_name)}'));
    await this.page.waitForLoadState('domcontentloaded');
    if (actionName) await clickByName(this.page, actionName).catch(async () => undefined);
  }}
"""


def deterministic_spec_from_contract(flow: dict[str, Any], test_contract: dict[str, Any], contract: dict[str, Any]) -> str:
    title = flow.get("title") or test_contract.get("targetTestTitle") or flow.get("id") or "Generated functional test"
    page_by_name = {str(p.get("targetClass")): p for p in contract.get("pages", []) or []}
    method_map = {
        str(p.get("targetClass")): {str(m.get("targetName")) for m in p.get("sourceMethods", []) or []} | {"open", "performAction"}
        for p in contract.get("pages", []) or []
    }

    page_names: list[str] = []
    for pf in flow.get("pageFunctions", []) or []:
        page = str(pf.get("page") or pf.get("targetPage") or "")
        if page and page in page_by_name and page not in page_names:
            page_names.append(page)
    for step in flow.get("steps", []) or []:
        page = str(step.get("page") or "")
        if page and page in page_by_name and page not in page_names:
            page_names.append(page)
    if not page_names and contract.get("pages"):
        page_names.append(str(contract["pages"][0].get("targetClass")))

    imports = []
    instances = []
    for page_name in page_names:
        imports.append(f"import {{ {page_name} }} from '../src/pages/{page_name}';")
        instances.append(f"    const {camel_name(page_name)} = new {page_name}(page);")

    step_lines = [
        "    const data = getTestData();",
        "    const baseUrl = getBaseUrl();",
        *instances,
        "",
    ]

    steps = build_executable_steps(flow, title, page_names)

    for index, step in enumerate(steps, start=1):
        action = clean_runtime_text(str(step.get("action") or f"Step {index}"))
        page_name = select_page_for_step(step, page_names)
        obj = camel_name(page_name) if page_name else ""
        fn = select_function_for_step(step, page_name, method_map, flow)
        expected = clean_runtime_text(str(step.get("expected") or action))
        if not obj:
            call = "await page.waitForLoadState('domcontentloaded');"
        elif fn == "open" or "open" in action.lower() or "launch" in action.lower() or "navigate" in action.lower():
            call = f"await {obj}.open(baseUrl);"
        elif is_assertion_like(fn):
            call = f"await {obj}.{fn}('{escape_ts(expected)}');"
        else:
            call = f"await {obj}.{fn}(data);"
        step_lines.append(f"    await test.step('{escape_ts(action)}', async () => {{ {call} }});")

    mapping_comment = f"source mapping: {escape_ts(str(flow.get('id') or test_contract.get('id') or 'generated'))}"
    return f"""import {{ test }} from '@playwright/test';
import {{ getBaseUrl, getTestData }} from '../src/fixtures/testData';
{chr(10).join(imports)}

test.describe('{escape_ts(str(flow.get('sourceTestClass') or 'Generated Suite'))}', () => {{
  test('{escape_ts(title)}', async ({{ page }}) => {{
    // {mapping_comment}
{chr(10).join(step_lines)}
  }});
}});
"""


def build_executable_steps(flow: dict[str, Any], title: str, page_names: list[str]) -> list[dict[str, Any]]:
    page_functions = [pf for pf in (flow.get("pageFunctions", []) or []) if isinstance(pf, dict)]
    if page_functions:
        steps: list[dict[str, Any]] = []
        for index, pf in enumerate(page_functions, start=1):
            page = str(pf.get("page") or pf.get("targetPage") or "")
            function = str(pf.get("function") or pf.get("targetMethod") or "performAction")
            steps.append({
                "action": clean_runtime_text(f"{humanize(function)} on {humanize(page)}"),
                "page": page,
                "function": function,
                "expected": "The expected functional state is available." if is_assertion_like(function) else "The action completes successfully.",
            })
        return steps

    raw_steps = flow.get("steps", []) or []
    if raw_steps:
        return raw_steps
    return [{"action": title, "page": page_names[0] if page_names else "", "function": "performAction", "expected": "Expected result is displayed."}]


def is_assertion_like(function_name: str) -> bool:
    lower = str(function_name).lower()
    return any(w in lower for w in ["verify", "assert", "check", "validate", "should", "displayed", "title", "message", "count", "error", "success", "get"])


def select_page_for_step(step: dict[str, Any], page_names: list[str]) -> str:
    page = str(step.get("page") or "")
    if page in page_names:
        return page
    if page and not page.endswith("Page") and f"{page}Page" in page_names:
        return f"{page}Page"
    return page_names[0] if page_names else ""


def select_function_for_step(step: dict[str, Any], page_name: str, method_map: dict[str, set[str]], flow: dict[str, Any]) -> str:
    raw = str(step.get("function") or "")
    if raw in method_map.get(page_name, set()):
        return raw
    if raw and raw[:1].upper() + raw[1:] in method_map.get(page_name, set()):
        return raw[:1].upper() + raw[1:]
    for pf in flow.get("pageFunctions", []) or []:
        if str(pf.get("page")) == page_name and str(pf.get("function")) in method_map.get(page_name, set()):
            return str(pf.get("function"))
    if "open" in str(step.get("action") or "").lower():
        return "open"
    return "performAction"


# Backward-compatible wrappers used by older code paths.
def deterministic_page_class(page_name: str, functions: list[str]) -> str:
    page_contract = {
        "targetClass": page_name if page_name.endswith("Page") else f"{page_name}Page",
        "sourceMethods": [{"targetName": f} for f in functions],
    }
    return deterministic_page_class_from_contract(page_contract)


def deterministic_spec(flow: dict[str, Any]) -> str:
    page_name = safe_name((flow.get("steps") or [{}])[0].get("page") or "Application", "ApplicationPage")
    if not page_name.endswith("Page"):
        page_name += "Page"
    contract = {"pages": [{"targetClass": page_name, "sourceMethods": [{"targetName": "performAction"}]}]}
    return deterministic_spec_from_contract(flow, {"id": flow.get("id")}, contract)


def clean_runtime_text(value: str) -> str:
    replacements = {
        "Selenium test method": "source test method",
        "Selenium test": "source test",
        "Selenium": "source",
        "TestNG": "test framework",
        "WebDriver": "browser",
        "WebElement": "element",
        "PageFactory": "page object setup",
        "@FindBy": "locator",
    }
    text = str(value)
    for old, new in replacements.items():
        text = text.replace(old, new).replace(old.lower(), new)
    return text


def humanize(name: str) -> str:
    text = name.replace("_", " ").replace("-", " ")
    text = ''.join((' ' + c if c.isupper() else c) for c in text).strip()
    return text or name


def escape_ts(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace("'", "\\'").replace("`", "\\`").replace("${", "\\${")


def escape_single(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace("'", "\\'")
