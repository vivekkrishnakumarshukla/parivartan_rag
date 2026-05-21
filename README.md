# Selenium Java POM → English Functional Tests → Playwright TypeScript RAG Migrator

This repository implements a strict, LLM-powered migration pipeline for your requested style:

1. Read a Selenium Java TestNG Page Object Model project.
2. Scan `@Test`, `@DataProvider`, Page Object classes/methods, and YAML test data.
3. Build a **strict one-to-one migration contract**.
4. Convert every Java test method into an English natural-language functional flow.
5. Generate a clean Playwright TypeScript framework from the English flows.
6. Convert YAML test data into Playwright-friendly YAML and JSON fixtures.
7. Validate that the generated Playwright TypeScript has no Selenium/TestNG/WebDriver flavor.

The migration is intentionally two-step:

```text
Selenium Java source evidence
        ↓
English natural-language functional flows
        ↓
Clean Playwright TypeScript framework
```

The generated Playwright project is **not** a direct line-by-line Java translation. It preserves the business behavior, test/page mapping, and data usage while removing Selenium-specific implementation style.

---

## Strict rules now integrated

The pipeline creates `workspace/migration-contract.json` during ingest and uses it as the guardrail for every later step.

Rules enforced by the contract:

- **One Java `@Test` method → one NL flow → one Playwright `.spec.ts` file.**
- **One Java Page Object file/class → one Playwright TypeScript page class file.**
- **Java page method names are preserved as Playwright page action method names wherever valid TypeScript allows it.**
- **Generated Playwright TypeScript must not contain Selenium/TestNG/Java flavor**, including `Selenium`, `WebDriver`, `WebElement`, `PageFactory`, `@FindBy`, `TestNG`, `driver.*`, `By.*`, or Java imports.
- **Playwright-native style is preferred**, using semantic helpers built over `getByRole`, `getByLabel`, `getByPlaceholder`, `getByTestId`, and `getByText`.
- YAML data is accessed through `src/fixtures/testData.ts`; credentials and data values are not hard-coded into specs.

Strict validation reports are generated at:

```text
workspace/strict-nl-validation-report.json
workspace/strict-playwright-validation-report.json
generated-playwright/source-map/strict-playwright-validation-report.json
```

---

## Architecture

```text
selenium-java-pom project
   │
   ├── Java scanner
   │     ├── TestNG @Test extraction
   │     ├── @DataProvider extraction
   │     ├── Page Object file/class extraction
   │     ├── Page Object method extraction
   │     └── method-call trace extraction
   │
   ├── YAML data scanner
   │     └── converts data to Playwright-friendly YAML + JSON
   │
   ├── Strict migration contract
   │     ├── one-to-one test mapping
   │     ├── one-to-one page mapping
   │     ├── source page method → target page method mapping
   │     └── generated-code validation rules
   │
   ├── RAG index
   │     ├── OpenAI embeddings
   │     └── local JSON vector store
   │
   ├── DeepSeek NL extractor
   │     └── Java test evidence → English functional flow
   │
   └── DeepSeek/strict generator
         └── English flow + contract + RAG context → Playwright TypeScript
```

Generated Playwright project shape:

```text
generated-playwright/
  package.json
  playwright.config.ts
  tsconfig.json
  .env.example
  source-map/
    migration-contract.json
    migration-contract.md
    manifest.json
    strict-playwright-validation-report.json
  src/
    fixtures/
      testData.ts
    pages/
      LoginPage.ts
      InventoryPage.ts
    support/
      semanticActions.ts
  tests/
    LoginTest_validUserCanLogin.spec.ts
    LoginTest_invalidUserCannotLogin.spec.ts
  test-data/
    testData.yaml
    testData.json
  functional-flows/
    LoginTestValidUserCanLogin.json
    LoginTestValidUserCanLogin.md
```

---

## Requirements

- Python 3.10+
- Node.js 18+
- DeepSeek API key for chat/code generation
- OpenAI API key for embeddings

Offline mode is available for pipeline smoke testing without API keys.

---

## Install

```bash
cd selenium_nl_playwright_rag
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

macOS/Linux:

```bash
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
pip install -e .
```

Create `.env`:

```bash
cp .env.example .env
```

Update values:

```env
DEEPSEEK_API_KEY=your_deepseek_key
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-pro
OPENAI_API_KEY=your_openai_key
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
RAG_TOP_K=8
```

---

## Where to place your Selenium Java project

Recommended structure:

```text
selenium_nl_playwright_rag/
  input/
    selenium-java-pom/
      pom.xml
      src/test/java/...
      src/main/java/...
      src/test/resources/...
```

The scanner recursively reads:

- `.java`
- `.yaml`
- `.yml`

So Maven, Gradle, and custom folder structures can still work as long as the source files are present.

---

## Run complete strict pipeline

```bash
python -m nl_playwright_rag run-all \
  --selenium-dir input/selenium-java-pom \
  --workspace workspace/my_migration \
  --output-dir generated-playwright
```

Windows PowerShell:

```powershell
python -m nl_playwright_rag run-all `
  --selenium-dir input/selenium-java-pom `
  --workspace workspace/my_migration `
  --output-dir generated-playwright
```

---

## Offline smoke test

This validates the pipeline mechanics without calling DeepSeek/OpenAI.

```bash
python -m nl_playwright_rag run-all \
  --selenium-dir samples/selenium-java-pom \
  --workspace workspace/sample_offline \
  --output-dir generated-playwright-sample \
  --offline
```

---

## Run step by step

### 1. Ingest Java/YAML and build RAG index + strict contract

```bash
python -m nl_playwright_rag ingest \
  --selenium-dir input/selenium-java-pom \
  --workspace workspace/my_migration
```

Outputs:

```text
workspace/my_migration/chunks.jsonl
workspace/my_migration/vector_store.json
workspace/my_migration/manifest.json
workspace/my_migration/migration-contract.json
workspace/my_migration/migration-contract.md
```

### 2. Generate English functional flows

```bash
python -m nl_playwright_rag extract-nl \
  --workspace workspace/my_migration
```

Outputs:

```text
workspace/my_migration/nl_flows/*.json
workspace/my_migration/nl_flows/*.md
workspace/my_migration/nl_flows_index.json
workspace/my_migration/strict-nl-validation-report.json
```

Each flow contains:

- source test file
- source class
- source method
- target Playwright spec
- page functions used
- YAML data references
- step-by-step English functional actions
- expected results
- evidence gaps
- one-to-one mapping details

### 3. Convert YAML test data

```bash
python -m nl_playwright_rag convert-data \
  --workspace workspace/my_migration \
  --output-dir generated-playwright
```

Outputs:

```text
generated-playwright/test-data/testData.yaml
generated-playwright/test-data/testData.json
generated-playwright/src/fixtures/testData.ts
```

### 4. Generate strict Playwright TypeScript framework

```bash
python -m nl_playwright_rag generate-playwright \
  --workspace workspace/my_migration \
  --output-dir generated-playwright
```

Outputs:

```text
generated-playwright/src/pages/*.ts
generated-playwright/tests/*.spec.ts
generated-playwright/source-map/*
generated-playwright/functional-flows/*
```

### 5. Validate strict mapping and no-Selenium-flavor output

```bash
python -m nl_playwright_rag validate-strict \
  --workspace workspace/my_migration \
  --output-dir generated-playwright
```

The command fails with exit code `1` if any one-to-one mapping is missing or if generated TypeScript contains forbidden Selenium/TestNG/WebDriver terms.

---

## Run generated Playwright project

```bash
cd generated-playwright
npm install
npx playwright install
npm run typecheck
npm test
```

Set your application URL:

```bash
cp .env.example .env
```

Then edit:

```env
BASE_URL=https://your-application-url
```

---

## Important behavior

### The system does not copy Selenium locators directly

Source locators and page methods are used as evidence, but the generated Playwright framework uses semantic Playwright helper methods. This removes old Selenium implementation flavor.

### One-to-one does not mean line-by-line Java translation

One-to-one means traceability is preserved:

```text
Java @Test method          → exact NL flow       → exact Playwright spec
Java Page Object class     → exact TS page file
Java Page Object method    → TS page method name
YAML source data           → Playwright fixture data
```

Implementation style is rewritten into clean Playwright TypeScript.

### Validation is intentionally strict

If an LLM returns Selenium-flavored TypeScript, the generator skips or replaces that output with deterministic strict Playwright files.

---

## Common commands

```bash
# Full pipeline
python -m nl_playwright_rag run-all --selenium-dir input/selenium-java-pom --workspace workspace/my_migration --output-dir generated-playwright

# Offline sample
python -m nl_playwright_rag run-all --selenium-dir samples/selenium-java-pom --workspace workspace/sample_offline --output-dir generated-playwright-sample --offline

# Validate only
python -m nl_playwright_rag validate-strict --workspace workspace/my_migration --output-dir generated-playwright

# Repair generated Playwright project with LLM
python -m nl_playwright_rag repair-playwright --workspace workspace/my_migration --output-dir generated-playwright
```

---

## Notes and limitations

- Without a live DOM, the page methods use resilient semantic helpers. For maximum locator accuracy, run Playwright codegen or your existing inspector workflow after generation and refine the semantic helpers/page actions.
- The strict validator checks generated TypeScript files. Functional flow Markdown/JSON may still mention source technology for traceability, but TypeScript output must be Playwright-native.
- Complex Java reflection, dynamic data providers, and custom framework utilities may need additional parser rules, but the contract/validator layer keeps mapping gaps visible instead of silently losing tests.
