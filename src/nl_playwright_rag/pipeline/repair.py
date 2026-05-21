from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from rich.console import Console

from ..config import Settings, require_api_keys
from ..llm import DeepSeekClient
from ..utils.fs import ensure_dir

console = Console()

REPAIR_SYSTEM = """
You are a senior Playwright TypeScript repair agent.
Given TypeScript compiler output and file contents, return JSON patches.
Rules:
- Output valid JSON only.
- Do not rewrite unrelated files.
- Preserve the generated framework structure.
- Fix TypeScript syntax/import/type errors.
Schema:
{
  "patches": [
    {"path": "tests/example.spec.ts", "content": "full corrected file content"}
  ],
  "summary": "what was fixed"
}
""".strip()


def repair_playwright(workspace: str | Path, output_dir: str | Path, settings: Settings) -> dict[str, Any]:
    output_dir = Path(output_dir)
    if not output_dir.exists():
        raise FileNotFoundError(output_dir)

    result = run_typecheck(output_dir)
    if result["returncode"] == 0:
        console.print("[green]TypeScript typecheck passed. No repair needed.[/green]")
        return {"status": "passed", "details": result}

    if settings.offline_mode:
        console.print("[yellow]Typecheck failed, but offline mode cannot call LLM repair.[/yellow]")
        return {"status": "failed_offline", "details": result}

    require_api_keys(settings, need_chat=True, need_embeddings=False)
    files = collect_repair_context(output_dir)
    user = f"""
TypeScript command failed.

COMMAND OUTPUT:
{result['stdout']}
{result['stderr']}

FILES:
{json.dumps(files, indent=2, ensure_ascii=False)}
""".strip()
    llm = DeepSeekClient(settings)
    response = llm.chat_json(REPAIR_SYSTEM, user)
    patches = response.get("patches", [])
    for patch in patches:
        rel = str(patch.get("path", "")).replace("\\", "/")
        content = patch.get("content", "")
        if not rel or not content:
            continue
        if rel.startswith("/") or ".." in Path(rel).parts:
            raise ValueError(f"Unsafe patch path: {rel}")
        path = output_dir / rel
        ensure_dir(path.parent)
        path.write_text(content, encoding="utf-8")
    second = run_typecheck(output_dir)
    status = "repaired" if second["returncode"] == 0 else "still_failing"
    console.print(f"[bold]{status}[/bold]")
    return {"status": status, "first": result, "second": second, "summary": response.get("summary")}


def run_typecheck(output_dir: Path) -> dict[str, Any]:
    cmd = ["npm", "run", "typecheck"]
    try:
        proc = subprocess.run(cmd, cwd=output_dir, text=True, capture_output=True, timeout=120)
        return {"returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}
    except FileNotFoundError:
        return {"returncode": 127, "stdout": "", "stderr": "npm not found. Install Node.js first."}
    except subprocess.TimeoutExpired as exc:
        return {"returncode": 124, "stdout": exc.stdout or "", "stderr": exc.stderr or "Timeout running npm run typecheck"}


def collect_repair_context(output_dir: Path) -> list[dict[str, str]]:
    files: list[dict[str, str]] = []
    for pattern in ["src/**/*.ts", "tests/**/*.ts", "playwright.config.ts", "package.json", "tsconfig.json"]:
        for p in output_dir.glob(pattern):
            if p.is_file():
                files.append({"path": str(p.relative_to(output_dir)).replace("\\", "/"), "content": p.read_text(encoding="utf-8")[:20000]})
    return files
