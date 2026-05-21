from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable


@dataclass
class JavaChunk:
    id: str
    kind: str
    file: str
    className: str | None
    methodName: str | None
    annotations: list[str]
    summary: str
    text: str
    metadata: dict

    def to_dict(self) -> dict:
        return asdict(self)


JAVA_EXTENSIONS = {".java"}


def scan_java_project(root: str | Path) -> list[dict]:
    root = Path(root)
    chunks: list[dict] = []
    for java_file in sorted(root.rglob("*.java")):
        chunks_for_file = scan_java_file(java_file, root)
        chunks.extend(c.to_dict() for c in chunks_for_file)
    return chunks


def scan_java_file(path: Path, project_root: Path) -> list[JavaChunk]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    rel = str(path.relative_to(project_root)).replace("\\", "/")
    class_name = find_class_name(text) or path.stem
    kind = classify_java_file(path, text)
    locators = extract_findby_locators(text)
    methods = extract_methods(text)

    chunks: list[JavaChunk] = []
    file_summary = summarize_file(kind, class_name, methods, locators)
    chunks.append(JavaChunk(
        id=f"file::{rel}",
        kind=kind,
        file=rel,
        className=class_name,
        methodName=None,
        annotations=[],
        summary=file_summary,
        text=trim_text(text, 20000),
        metadata={"locators": locators, "methodCount": len(methods)},
    ))

    for m in methods:
        m_kind = classify_method(kind, m["annotations"], m["name"])
        summary = summarize_method(class_name, m, locators)
        chunks.append(JavaChunk(
            id=f"method::{rel}::{m['name']}",
            kind=m_kind,
            file=rel,
            className=class_name,
            methodName=m["name"],
            annotations=m["annotations"],
            summary=summary,
            text=trim_text(m["text"], 12000),
            metadata={"signature": m["signature"], "locators": locators, "calls": extract_method_calls(m["text"]), "locatorsUsed": extract_locator_hits(m["text"], locators)},
        ))
    return chunks


def find_class_name(text: str) -> str | None:
    m = re.search(r"\b(?:public\s+)?(?:abstract\s+|final\s+)?class\s+(\w+)", text)
    return m.group(1) if m else None


def classify_java_file(path: Path, text: str) -> str:
    lower = str(path).lower()
    if "@test" in text.lower() or "org.testng" in text.lower() or lower.endswith("test.java") or "/tests/" in lower or "\\tests\\" in lower:
        return "test_file"
    if "@findby" in text.lower() or "pagefactory" in text.lower() or lower.endswith("page.java") or "/page" in lower or "\\page" in lower:
        return "page_file"
    return "support_file"


def classify_method(file_kind: str, annotations: list[str], name: str) -> str:
    ann = "\n".join(annotations).lower()
    if "@test" in ann:
        return "test_method"
    if "@dataprovider" in ann:
        return "data_provider_method"
    if any(a in ann for a in ["@before", "@after"]):
        return "test_lifecycle_method"
    if file_kind == "page_file":
        return "page_method"
    return "support_method"


def extract_findby_locators(text: str) -> list[dict[str, str]]:
    pattern = re.compile(
        r"@FindBy\s*\((?P<args>.*?)\)\s*(?:private|public|protected)?\s*(?:WebElement|List\s*<\s*WebElement\s*>)\s+(?P<name>\w+)",
        flags=re.S,
    )
    locators: list[dict[str, str]] = []
    for m in pattern.finditer(text):
        args = " ".join(m.group("args").split())
        how = "unknown"
        value = args
        kv = re.search(r"(id|name|xpath|css|cssSelector|className|linkText|partialLinkText|tagName)\s*=\s*\"([^\"]+)\"", args)
        if kv:
            how = kv.group(1)
            value = kv.group(2)
        locators.append({"name": m.group("name"), "how": how, "value": value, "raw": args})
    return locators


def extract_methods(text: str) -> list[dict]:
    # Matches common Java method signatures and uses brace matching for body.
    signature_re = re.compile(
        r"(?P<annotations>(?:\s*@\w+(?:\([^)]*\))?\s*)*)"
        r"(?P<signature>(?:public|private|protected)\s+(?:static\s+)?(?:final\s+)?[\w<>\[\], ?]+\s+(?P<name>\w+)\s*\([^;{}]*\)\s*(?:throws\s+[\w, ]+\s*)?)\{",
        flags=re.S,
    )
    methods: list[dict] = []
    for m in signature_re.finditer(text):
        start_brace = m.end() - 1
        end = find_matching_brace(text, start_brace)
        if end == -1:
            continue
        annotations = [a.strip() for a in re.findall(r"@\w+(?:\([^)]*\))?", m.group("annotations") or "", flags=re.S)]
        method_text = text[m.start():end + 1]
        methods.append({
            "name": m.group("name"),
            "signature": " ".join(m.group("signature").split()),
            "annotations": annotations,
            "text": method_text,
        })
    return methods


def find_matching_brace(text: str, open_index: int) -> int:
    depth = 0
    in_str = False
    escape = False
    for i in range(open_index, len(text)):
        ch = text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
    return -1



def extract_method_calls(method_text: str) -> list[str]:
    ignored = {
        "if", "for", "while", "switch", "catch", "return", "new", "assert",
        "String", "Integer", "Boolean", "List", "Map", "System", "Arrays"
    }
    calls = []
    for name in re.findall(r"\b([A-Za-z_$][\w$]*)\s*\(", method_text):
        if name not in ignored and name not in calls:
            calls.append(name)
    return calls[:80]


def extract_locator_hits(method_text: str, locators: list[dict[str, str]]) -> list[str]:
    hits = []
    for locator in locators:
        name = locator.get("name", "")
        if name and re.search(rf"\b{re.escape(name)}\b", method_text) and name not in hits:
            hits.append(name)
    return hits

def summarize_file(kind: str, class_name: str, methods: list[dict], locators: list[dict]) -> str:
    method_names = ", ".join(m["name"] for m in methods[:20])
    locator_names = ", ".join(l["name"] for l in locators[:20])
    return f"{kind} class {class_name}. Methods: {method_names}. Locators: {locator_names}."


def summarize_method(class_name: str, m: dict, locators: list[dict]) -> str:
    calls = sorted(set(re.findall(r"\b(\w+)\s*\(", m["text"])))[:30]
    locator_hits = [l["name"] for l in locators if l["name"] in m["text"]]
    return f"Method {class_name}.{m['name']} annotations={m['annotations']} calls={calls} locators={locator_hits}"


def trim_text(text: str, max_chars: int) -> str:
    text = text.strip()
    return text if len(text) <= max_chars else text[:max_chars] + "\n/* ...trimmed... */"
