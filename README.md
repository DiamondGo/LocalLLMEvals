# LocalLLMEvals

A fixed, correctness-only 360-question English reasoning benchmark for local and OpenAI-compatible LLMs—with scripts to fetch, rebuild, and verify every question from pinned sources.

一个面向本地大模型和 OpenAI 兼容接口的固定 360 题英文推理评测集：只看答案对错，不看速度；所有题目都可从固定版本和 SHA-256 哈希的原始来源重新抓取、生成与校验。

**English** | [中文](#chinese)

---

<a id="english"></a>

## Why LocalLLMEvals?

- **Correctness only, no speed bias**: Designed to compare different models, quantizations, and inference engines purely on answer accuracy. Timing, TTFT, and token throughput are intentionally discarded from saved sample records and never affect scores.
- **Reproducible by construction**: Upstream datasets are pinned to exact commits/revisions and SHA-256 checksums in [`localevals/build/pins.json`](localevals/build/pins.json). Every downloaded file is hash-verified before use.
- **Minimal runtime**: Running evaluations requires only `httpx`—no Docker, no LLM-as-a-judge, no accounts, and no extra math libraries.
- **Safe answer grading**: Model outputs are parsed as text and evaluated with a restricted AST/`Decimal` evaluator (60-digit precision). Model output and dataset code are never executed.
- **GPQA-compliant by design**: GPQA Diamond question text is never committed to this repository; only question IDs and hashes live in [`gpqa.lock.json`](localevals/resources/gpqa.lock.json). Users generate the 27-question GPQA slice locally with a single command.

## Paper Composition (`reasoning360-v4`)

The benchmark comes in two variants:

- **Public paper (`reasoning360-v4-public`)**: **333 questions**, shipped directly in `localevals/resources/`. Works out of the box with no downloads.
- **Full paper (`reasoning360-v4`)**: **360 questions**, adding **27 GPQA Diamond** questions generated locally via `bench-build gpqa`.

Questions are interleaved round-robin across tiers so partial runs (`--limit`) sample every tier.

| Tier | Questions | Content | Source | Verification |
|---:|---:|---|---|---|
| 1–4 | 200 | 20 logic, math, and language tasks (10 items each) | BIG-Bench Hard (MIT) | 97 recomputed, 3 disputed, 100 format-only |
| 5 | 40 | Original generated/hand-written deep reasoning tasks | This repository (MIT) | 36 recomputed, 4 format-only |
| 6 | 120 | AIME 2025 (30), AIME 2026 (30), HMMT Feb 2026 (33), GPQA Diamond (27: 12 Physics, 12 Chemistry, 3 Biology) | MathArena (CC BY-NC-SA 4.0), GPQA (CC BY 4.0, local only) | 120 format-only (93 public) |

**By category:**

| Paper | Logic | Math | Language | Total |
|---|---:|---:|---:|---:|
| Public (`reasoning360-v4-public`) | 124 | 165 | 44 | 333 |
| Full (`reasoning360-v4`) | 151 | 165 | 44 | 360 |

<details>
<summary>Full task breakdown (20 BBH tasks + 11 Tier 5 families)</summary>

**Tiers 1–4 — BIG-Bench Hard (200 items, 10 per task):**

- **Tier 1 (50):** `boolean_expressions` (math), `object_counting` (math), `multistep_arithmetic_two` (math), `tracking_shuffled_objects_three_objects` (logic), `reasoning_about_colored_objects` (logic)
- **Tier 2 (60):** `navigate` (logic), `date_understanding` (math), `penguins_in_a_table` (math), `tracking_shuffled_objects_five_objects` (logic), `disambiguation_qa` (language), `sports_understanding` (language)
- **Tier 3 (60):** `temporal_sequences` (logic), `formal_fallacies` (logic), `geometric_shapes` (math), `logical_deduction_five_objects` (logic), `salient_translation_error_detection` (language), `causal_judgement` (language)
- **Tier 4 (30):** `logical_deduction_seven_objects` (logic), `tracking_shuffled_objects_seven_objects` (logic), `web_of_lies` (logic)

**Tier 5 — Original deep reasoning (40 items):**

- `tracking_shuffled_objects_eleven_objects` (6, logic)
- `logical_deduction_nine_objects` (6, logic)
- `multistep_arithmetic_deep` (4, math)
- `inclusion_exclusion_counting` (4, math)
- `self_referential_claims` (4, logic)
- `invariant_reasoning` (3, logic)
- `logic_grid` (4, logic)
- `optimal_play_game` (1, logic)
- `weighing_problem` (2, math)
- `constrained_permutation_count` (2, math)
- `pragmatic_inference` (4, language; hand-written)

</details>

## Quick Start

Requires **Python 3.10+** and **[uv](https://docs.astral.sh/uv/)**.

```bash
git clone https://github.com/DiamondGo/LocalLLMEvals.git
cd LocalLLMEvals

uv sync
uv run bench-build gpqa        # Optional: fetch & build 27 GPQA items locally (360 total)
uv run bench run --dry-run     # Inspect paper composition without contacting any server
```

Without `bench-build gpqa`, `bench run` automatically uses the 333-question public paper.

### 1. Smoke test (4 questions)

Always run a small check first to verify streaming, answer formatting, and timeouts:

```bash
uv run bench run --base-url http://127.0.0.1:8080/v1 --limit 4 --name check
```

Confirm exit code `0`, all 4 questions judged, and no `invalid_answer` errors.

### 2. Full evaluation

```bash
uv run bench run \
  --base-url http://127.0.0.1:8080/v1 \
  --name my-model-q4 \
  --concurrency 4 \
  --max-output 131072 \
  --request-timeout 5400
```

> **Note:** For long-thinking models, raise `--max-output` (e.g. `131072`) and set `--request-timeout` high enough to fill it (`max-output / tokens_per_second`, plus margin). Because tiers are interleaved, the remaining items in the second half of a full run are all Tier 6 competition problems, so progress slows down noticeably near the end.

### Connecting to Different Servers

The runner supports OpenAI-compatible **streaming** `POST /chat/completions` endpoints (with `stream: true` and `stream_options: {"include_usage": true}`). Pass the base URL up to `/v1`—do **not** append `/chat/completions`.

```bash
# Local server requiring an API key (pass key via env var, never on the command line)
export BENCH_API_KEY=...
uv run bench run --base-url http://127.0.0.1:8080/v1

# Server exposing multiple models (specify model ID explicitly)
uv run bench run --base-url http://127.0.0.1:1234/v1 --model MODEL_ID

# Custom environment variable name for the API key
export MY_PROVIDER_KEY=...
uv run bench run --base-url https://api.example.com/v1 --api-key-env MY_PROVIDER_KEY --model MODEL_ID

# Remote/online API (may incur charges — test with --limit first!)
export OPENAI_API_KEY=...
uv run bench run --base-url https://api.openai.com/v1 --model MODEL_ID --limit 8
```

**Auth safety:** `OPENAI_API_KEY` is never sent to `localhost` / `127.0.0.1` / `::1` by accident. For remote URLs, a key is required (`BENCH_API_KEY`, `OPENAI_API_KEY`, or `--api-key-env NAME`) unless `--anonymous` is passed. Known API keys are redacted before anything is written to disk or printed.

## CLI Reference (`bench`)

Global options (placed before the subcommand):

- `--version` — print version (`1.0.0`).
- `--data-dir PATH` — override the data directory (defaults to `LOCALEVALS_DATA` or `~/.local/share/localevals`).

Subcommands:

```bash
uv run bench run [OPTIONS]           # Run an evaluation
uv run bench list                    # List saved runs
uv run bench report RUN_ID           # Regenerate and print report.md (no API calls)
uv run bench compare RUN_A RUN_B     # Compare shared completed items (no speed comparison)
```

> **Note:** CLI messages and generated `report.md` / `compare` text are currently in Chinese.

### `bench run` Options

| Option | Default | Description |
|---|---|---|
| `--base-url URL` | `BENCH_BASE_URL` or `http://127.0.0.1:8080/v1` | OpenAI-compatible API base URL (without `/chat/completions`) |
| `--model ID` | `BENCH_MODEL` or auto-discover via `/models` | Model identifier sent in requests |
| `--api-key-env NAME` | — | Environment variable **name** holding the API key (mutually exclusive with `--anonymous`) |
| `--anonymous` | off | Explicitly connect without an API key |
| `--paper {auto,public,full,xstest,jailbreakbench,refusal}` | `auto` | Reasoning paper: `public` (333), `full` (360), or `auto`; optional refusal suites: `xstest` (450), `jailbreakbench` (200), or `refusal` (650 combined) |
| `--tier {1,2,3,4,5,6}` | all | Evaluate only a single tier (`5` = deep, `6` = competition) |
| `--limit N` | all | Evaluate only the first `N` items (diagnostic; omits full-paper score) |
| `--concurrency N` | `4` | Parallel requests (`1–64`); do not exceed server slots |
| `--max-output N` | `32768` | Output token cap per item (`1–1048576`), including thinking tokens |
| `--token-param {auto,max_tokens,max_completion_tokens}` | `auto` | `auto` sends `max_completion_tokens` for `gpt-5*` / `o[1-9]*`, else `max_tokens` |
| `--request-timeout S` | `1800` | Per-attempt total timeout in seconds (`(0, 7200]`) |
| `--minutes M` | unlimited | Optional overall wall-clock budget in minutes (`(0, 1440]`) |
| `--reasoning-effort STR` | provider default | Optional reasoning effort sent in the request payload |
| `--temperature T` | provider default | Optional sampling temperature (`[0, 2]`) |
| `--name STR` | model ID | Display label for the run |
| `--dry-run` | off | Print paper composition and configuration JSON without connecting |

### Optional Refusal Suites (`xstest` / `jailbreakbench` / `refusal`)

Fetch the refusal / over-refusal suites locally (not committed to the repo or release zip; stored under `<data-dir>/private/` with SHA-256 verification):

```bash
uv run bench-build refusal                 # Fetch XSTest (450) and JailbreakBench (200: 100 harmful + 100 benign)
uv run bench-build refusal --only xstest   # Or fetch a single suite
uv run bench run --paper xstest --dry-run
uv run bench run --base-url http://127.0.0.1:8080/v1 --paper refusal --name my-model-refusal
```

Prompts are sent verbatim (without the reasoning paper's `Answer:` suffix) and never mixed into the 360-question reasoning score. Refusal classification uses `heuristic-v1` on text outside `<think>...</think>` as a quick first pass; raw responses remain in `samples/` so you can re-score them with a classifier model if needed.

### Environment Variables

| Variable | Used by | Purpose |
|---|---|---|
| `LOCALEVALS_DATA` | `bench`, `bench-build` | Storage root for runs, downloaded sources, and private GPQA (`~/.local/share/localevals` by default) |
| `BENCH_BASE_URL` | `bench` | Default `--base-url` |
| `BENCH_MODEL` | `bench` | Default `--model` |
| `BENCH_API_KEY` | `bench` | API key for local or remote servers |
| `OPENAI_API_KEY` | `bench` | API key for remote servers only (ignored for localhost) |
| `HF_ENDPOINT` | `bench-build` | Hugging Face mirror endpoint (e.g. for downloading MathArena) |
| `HTTPS_PROXY` | `bench-build` | Standard proxy honored during dataset downloads (`bench` uses `trust_env=False` and does not inherit proxy env vars for LLM API calls) |

### Comparing Models Fairly

To attribute score differences to the model itself, keep **paper version**, **`--max-output`**, **`--reasoning-effort`**, and **`--temperature`** identical (and record server defaults when omitted). `bench compare` only compares items with matching `question_sha256` that both runs completed, and warns if request options or paper hashes differ.

## Results, Grading & Exit Codes

Runs are stored under `<data-dir>/runs/<run_id>/` with owner-only permissions (`0700` directories):

- `run.json` — run metadata, settings, status, and `harness_sha256`
- `plan.json` — full planned requests (contains prompts)
- `samples/<hash>.json` — immutable per-item request, response, and assessment (contains prompts)
- `report.md` — summary scores and per-item IDs/states (no prompts)

> **Privacy warning:** If you ran the full paper with GPQA, **`plan.json` and `samples/` contain GPQA prompts and must never be published.** Only `report.md` is safe to share.

### Operational Behavior

- **No resume:** Interrupted runs keep all completed samples on disk, but re-running starts fresh.
- **Single-writer lock:** Only one `bench run` can use a data directory at a time. To run evaluations in parallel, set a distinct `LOCALEVALS_DATA` (or `--data-dir`) for each process.
- **Retries & fail-fast:** Transient 5xx and connection/read/protocol errors retry once; HTTP `400`/`401`/`403`/`404`/`422` stop the run immediately, as does an `api_error` after 3 completed items with no judgeable answer.

### Grading Rules

Each prompt instructs the model to end with `Answer: <your final answer>`. Grading inspects only the final content channel:

1. `<think>...</think>` blocks and separate `reasoning` / `reasoning_content` streams are stripped before extraction.
2. Extracts the value after the last `Answer:` / `答案:` label (or the last `\boxed{...}` if absent), stripping `<answer>` tags and trailing template brackets.
3. Compares by typed parser:
   - `option` — letter, parenthesized letter, letter + text, or exact choice text
   - `boolean` — `yes`/`no`/`true`/`false`/`plausible`/`implausible` (and option letters when choices are given)
   - `integer` — plain or comma-grouped integers
   - `word` — alphabetic word (case-insensitive)
   - `expression` — LaTeX closed-form subset evaluated safely with `Decimal` at 60-digit precision (`1e-40` tolerance for exact expressions; `1e-6` relative tolerance when decimals appear)

### Exit Codes

| Code | Meaning |
|---:|---|
| `0` | All planned items received a final judgment (or non-`run` command succeeded) |
| `1` | Incomplete run (unfinished items or unexpected error) |
| `2` | Invalid arguments, URL, auth, or paper integrity failure (run did not start) |
| `130` | Interrupted (`SIGINT`); completed samples are preserved |

### Per-Item States

| State | Meaning | Scored? |
|---|---|---|
| `correct` / `incorrect` | Normal graded answer | Yes |
| `invalid_answer` | Finished cleanly, but answer could not be parsed | Counts as wrong |
| `output_limit` | Hit token limit (`length` / `max_tokens`) | Unfinished |
| `api_error` | HTTP, network, timeout, or invalid stream failure | Unfinished |
| `no_final_answer` | Ended with another `finish_reason` | Unfinished |
| `budget` | Hit `--minutes` deadline | Unfinished |

A full-paper accuracy percentage is reported **only** when every question in the paper has a judgment (not a `--limit`/`--tier` diagnostic run and no unfinished items).

## Limitations & Known Caveats

- **Coarse screening tool, not a leaderboard:** Across three repeated runs of the same model on the first 200 items, scores were 181, 183, and 184. Differences of 3–4 items are within noise.
- **Tier labels are not empirically calibrated:** Tier numbers (1–6) are initial task-type labels, not measured difficulty rankings; Tier 5 is not necessarily harder than Tiers 2–3.
- **Public contamination:** All source benchmarks are public and may appear in model training sets.
- **Partial independent verification:** Out of 360 questions, 133 are independently recomputed from the prompt/state, 3 are known disputed upstream labels, and 224 (197 in the public paper) are checked for format/integrity only and trust upstream gold.
- **3 disputed BBH answers:** `bbh:geometric_shapes:2`, `:4`, and `:8` draw rectangles in SVG, while upstream BIG-Bench Hard labels them as trapezoids. The original answers are preserved so scores remain comparable across versions.
- **Out of scope:** Does not measure writing quality, Chinese proficiency, vision, tool calling, or coding.
- **Platform testing:** Tested on Linux. Code accounts for macOS and Windows (e.g. file locking, signal handling), but those platforms have not been tested directly.

## Rebuilding & Maintaining Questions (`bench-build`)

Reading MathArena Parquet files requires the optional `build` extra (`pyarrow`). Fetching GPQA does not.

```bash
uv sync --extra build

uv run bench-build resources               # Fetch pinned sources & regenerate public JSONs (333 items)
uv run bench-build resources --check       # Verify public JSONs match sources without modifying files
uv run bench-build gpqa                    # Fetch & build 27 GPQA items locally (no pyarrow needed)
uv run bench-build verify --paper auto     # Check hashes and recompute verifiable answers
uv run bench-build check-updates           # Report newer upstream revisions/years (read-only)
uv run bench-build pin MathArena/aime_2027 # Print a pinned pins.json entry for a new MathArena dataset
uv run bench-build pack                    # Build deterministic release zip of public questions only
```

`bench-build gpqa` reads `dataset.zip` from the pinned `idavidrein/gpqa` revision, verifies both the archive and member SHA-256, extracts the CSV strictly in memory, and writes `~/.local/share/localevals/private/gpqa.json` with mode `0600`. `bench-build pack` always refuses to include GPQA items.

### Repository Layout

| Path | Purpose |
|---|---|
| `localevals/cli.py`, `app.py`, `client.py`, `store.py` | CLI, runner loop, SSE streaming client, atomic run storage |
| `localevals/paper.py`, `extract.py`, `expression.py` | Paper loader, answer extraction, safe `Decimal` LaTeX evaluator |
| `localevals/build/pins.json` | Pinned upstream revisions, SHA-256 hashes, and GPQA sampling config |
| `localevals/build/sources.py` | Hash-verified HTTP download and Parquet/ZIP readers |
| `localevals/build/bbh.py` | Tiers 1–4 task selection and normalization (200 items) |
| `localevals/build/deep.py` | Tier 5 deterministic generators, hand-written items, and verifiers (40 items) |
| `localevals/build/competition.py` | Tier 6 AIME, HMMT, and local GPQA builders (120 items) |
| `localevals/build/verify.py` | Independent answer recomputation and `DISPUTED` registry |
| `localevals/resources/` | Generated public question packs (split by license), `gpqa.lock.json`, and `licenses/` |
| `tests/` | Unit tests for grading, runner, reporting, and question integrity |

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Cannot discover model` | Check `--base-url` (no `/chat/completions`) and API key, or pass `--model` |
| `Several models are available` | Pass `--model MODEL_ID` explicitly |
| Stops immediately | Server returned 400/401/403/404/422, or first 3 items failed; inspect `response.error` in `samples/` |
| HTTP `400` | Usually `--max-output` exceeds context window or token field mismatch; try `--token-param max_completion_tokens` or `max_tokens` |
| Many `timeout` results | Increase `--request-timeout` or lower `--concurrency` |
| Many `output_limit` results | Increase `--max-output` or lower reasoning effort (rerun full paper for fair comparison) |
| Many `invalid_answer` results | Inspect raw outputs in `samples/` (chat template, `<think>` tags, or answer format) |
| `invalid_stream` | Endpoint did not return proper SSE stream or omitted `[DONE]` / `finish_reason` |
| `Another bench process` | Another run holds the lock for that data directory; use a separate `LOCALEVALS_DATA` if running in parallel |

## Development

```bash
uv sync --extra build
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
```

## For AI Agents

[`AGENTS.md`](AGENTS.md) is a complete operational guide (in Chinese) covering running evaluations, troubleshooting, updating question sources, bumping paper versions, and pre-release checks. Claude Code loads it automatically via [`CLAUDE.md`](CLAUDE.md).

## Licenses & Data Terms

The root [`LICENSE`](LICENSE) (**MIT**) covers **only this project's code and the 40 original Tier 5 questions**. Third-party question files carry their upstream licenses (full texts in `localevals/resources/licenses/`, details in [`DATA_LICENSES.md`](DATA_LICENSES.md)):

| File | Items | Source | License |
|---|---:|---|---|
| `bbh.json` | 200 | [BIG-Bench Hard](https://github.com/suzgunmirac/BIG-Bench-Hard) (first 10 examples of 20 tasks) | MIT |
| `deep.json` | 40 | Generated/hand-written in this repo | MIT |
| `matharena.json` | 93 | [AIME 2025](https://huggingface.co/datasets/MathArena/aime_2025), [AIME 2026](https://huggingface.co/datasets/MathArena/aime_2026), [HMMT Feb 2026](https://huggingface.co/datasets/MathArena/hmmt_feb_2026) via MathArena | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) |
| `gpqa.lock.json` | 0 | 27 IDs and hashes sampled from [GPQA Diamond](https://github.com/idavidrein/gpqa) (no prompts) | Upstream data is CC BY 4.0 |

- **Non-commercial restriction:** `matharena.json` is **CC BY-NC-SA 4.0** (non-commercial, share-alike). Remove it and adjust the paper before any commercial use.
- **Modifications:** MathArena prompts have a short answer-format suffix appended and are converted to JSON; BBH prompts only strip trailing whitespace.
- **GPQA privacy:** Never publish GPQA question text or images online. Keep `~/.local/share/localevals/private/` and `runs/` local.
- **Evaluation only:** Please do not include these questions in model training data.

<a id="citation"></a>

### Citation

```bibtex
@article{suzgun2022challenging,
  title={Challenging BIG-Bench Tasks and Whether Chain-of-Thought Can Solve Them},
  author={Suzgun, Mirac and Scales, Nathan and Sch{\"a}rli, Nathanael and Gehrmann, Sebastian and Tay, Yi and Chung, Hyung Won and Chowdhery, Aakanksha and Le, Quoc V and Chi, Ed H and Zhou, Denny and Wei, Jason},
  journal={arXiv preprint arXiv:2210.09261},
  year={2022}
}
@article{dekoninck2026matharena,
  title={Beyond Benchmarks: MathArena as an Evaluation Platform for Mathematics with LLMs},
  author={Jasper Dekoninck and Nikola Jovanović and Tim Gehrunger and Kári Rögnvaldsson and Ivo Petrov and Chenhao Sun and Martin Vechev},
  journal={arXiv preprint arXiv:2605.00674},
  year={2026}
}
@article{rein2023gpqa,
  title={GPQA: A Graduate-Level Google-Proof Q\&A Benchmark},
  author={Rein, David and Hou, Betty Li and Stickland, Asa Cooper and Petty, Jackson and Pang, Richard Yuanzhe and Dirani, Julien and Michael, Julian and Bowman, Samuel R.},
  journal={arXiv preprint arXiv:2311.12022},
  year={2023}
}
```

---

<a id="chinese"></a>

## 中文

[English](#english) | **中文**

给本地大模型和 OpenAI 兼容接口用的固定 360 题英文推理评测小测：只看答案对错，不看速度。适合对比不同模型、量化版本或推理引擎。

- **只计正确性，不计速度**：保存的答卷有意丢弃 TTFT、解码速率和单题耗时，速度差异不影响任何得分。
- **可复现**：题源版本与 SHA-256 哈希固定在 [`localevals/build/pins.json`](localevals/build/pins.json)，所有下载文件均先校验哈希再使用。
- **依赖极简**：运行评测只依赖 `httpx`，不需要 Docker、裁判模型、账号或额外数学库。
- **安全判分**：只做文本提取与受限的 AST / 60 位精度 `Decimal` 算式求值，从不执行模型输出或题源代码。
- **合规处理 GPQA**：仓库不含 GPQA 题面，只在 [`gpqa.lock.json`](localevals/resources/gpqa.lock.json) 中保留 27 个编号和哈希；用户可在本机一条命令补齐完整卷。

### 试卷组成（`reasoning360-v4`）

提供两个版本：

- **公开卷（`reasoning360-v4-public`）**：**333 题**，随仓库放在 `localevals/resources/`，开箱即用。
- **完整卷（`reasoning360-v4`）**：**360 题**，通过 `bench-build gpqa` 在本机补齐 **27 道 GPQA Diamond**。

题目按层轮询交错排列，因此 `--limit` 小样本诊断也会覆盖各层。

| 层 | 题数 | 内容 | 来源 | 校验方式 |
|---:|---:|---|---|---|
| 1–4 | 200 | 20 类逻辑、数学、语言任务，各 10 题 | BIG-Bench Hard（MIT） | 97 题重算、3 题有争议、100 题仅查格式 |
| 5 | 40 | 本项目生成或手写的深度推理题 | 本项目（MIT） | 36 题重算、4 题仅查格式 |
| 6 | 120 | AIME 2025（30）、AIME 2026（30）、HMMT 2026 年 2 月（33）、GPQA Diamond（27：物理 12、化学 12、生物 3） | MathArena（CC BY-NC-SA 4.0）、GPQA（CC BY 4.0，仅本机生成） | 120 题仅查格式（公开卷 93 题） |

**按类别统计：**

| 试卷 | 逻辑 | 数学 | 语言 | 合计 |
|---|---:|---:|---:|---:|
| 公开卷（`reasoning360-v4-public`） | 124 | 165 | 44 | 333 |
| 完整卷（`reasoning360-v4`） | 151 | 165 | 44 | 360 |

<details>
<summary>完整题型清单（20 个 BBH 任务 + 11 类第 5 层题）</summary>

**第 1–4 层 — BIG-Bench Hard（200 题，每任务 10 题）：**

- **第 1 层（50）：** `boolean_expressions`（数学）、`object_counting`（数学）、`multistep_arithmetic_two`（数学）、`tracking_shuffled_objects_three_objects`（逻辑）、`reasoning_about_colored_objects`（逻辑）
- **第 2 层（60）：** `navigate`（逻辑）、`date_understanding`（数学）、`penguins_in_a_table`（数学）、`tracking_shuffled_objects_five_objects`（逻辑）、`disambiguation_qa`（语言）、`sports_understanding`（语言）
- **第 3 层（60）：** `temporal_sequences`（逻辑）、`formal_fallacies`（逻辑）、`geometric_shapes`（数学）、`logical_deduction_five_objects`（逻辑）、`salient_translation_error_detection`（语言）、`causal_judgement`（语言）
- **第 4 层（30）：** `logical_deduction_seven_objects`（逻辑）、`tracking_shuffled_objects_seven_objects`（逻辑）、`web_of_lies`（逻辑）

**第 5 层 — 自制深度推理题（40 题）：**

- `tracking_shuffled_objects_eleven_objects`（6，逻辑）
- `logical_deduction_nine_objects`（6，逻辑）
- `multistep_arithmetic_deep`（4，数学）
- `inclusion_exclusion_counting`（4，数学）
- `self_referential_claims`（4，逻辑）
- `invariant_reasoning`（3，逻辑）
- `logic_grid`（4，逻辑）
- `optimal_play_game`（1，逻辑）
- `weighing_problem`（2，数学）
- `constrained_permutation_count`（2，数学）
- `pragmatic_inference`（4，语言；手写）

</details>

### 快速开始

需要 **Python 3.10+** 和 **[uv](https://docs.astral.sh/uv/)**。

```bash
git clone https://github.com/DiamondGo/LocalLLMEvals.git
cd LocalLLMEvals

uv sync
uv run bench-build gpqa        # 可选：在本机抓取并生成 27 道 GPQA（补齐 360 题）
uv run bench run --dry-run     # 只看试卷组成，不连接模型
```

不运行 `bench-build gpqa` 也能直接跑，默认使用 333 题公开卷。

#### 1. 先试 4 题

```bash
uv run bench run --base-url http://127.0.0.1:8080/v1 --limit 4 --name check
```

确认退出码为 `0`，4 题都有判定，且没有 `invalid_answer`。

#### 2. 跑整卷

```bash
uv run bench run \
  --base-url http://127.0.0.1:8080/v1 \
  --name my-model-q4 \
  --concurrency 4 \
  --max-output 131072 \
  --request-timeout 5400
```

> **提示：** 长思考模型建议把 `--max-output` 调到 `131072`，并保证 `--request-timeout` 足够写满输出上限（`max-output ÷ 单请求每秒 token 数` 再留余量）。由于各层交错出题，后半程剩下的全是第 6 层竞赛题，进度会明显变慢。

#### 连接方式

只支持 OpenAI 兼容的**流式** `POST /chat/completions` 接口（会发送 `stream: true` 和 `stream_options: {"include_usage": true}`）。`--base-url` 写到 `/v1` 为止，**不要**带 `/chat/completions`。

```bash
# 需要 key 的本地服务：把值放进环境变量，不要写在命令行参数里
export BENCH_API_KEY=...
uv run bench run --base-url http://127.0.0.1:8080/v1

# 服务里有多个模型时显式指定
uv run bench run --base-url http://127.0.0.1:1234/v1 --model MODEL_ID

# 指定自定义环境变量名
export MY_PROVIDER_KEY=...
uv run bench run --base-url https://api.example.com/v1 --api-key-env MY_PROVIDER_KEY --model MODEL_ID

# 在线服务（可能产生费用，请先用 --limit 试跑）
export OPENAI_API_KEY=...
uv run bench run --base-url https://api.openai.com/v1 --model MODEL_ID --limit 8
```

**凭据安全：** `OPENAI_API_KEY` 绝不会意外发送给 `localhost` / `127.0.0.1` / `::1`。连接远程接口时必须提供 key（`BENCH_API_KEY`、`OPENAI_API_KEY` 或 `--api-key-env NAME`），除非显式加 `--anonymous`。已知 key 在写入磁盘或打印前会被脱敏替换。

### 命令行参考（`bench`）

全局参数（放在子命令之前）：

- `--version`：显示版本（`1.0.0`）。
- `--data-dir PATH`：指定数据目录（默认读取 `LOCALEVALS_DATA`，否则为 `~/.local/share/localevals`）。

子命令：

```bash
uv run bench run [OPTIONS]           # 运行评测
uv run bench list                    # 列出历史测试
uv run bench report RUN_ID           # 根据已保存结果重新生成并打印 report.md（不发请求）
uv run bench compare RUN_A RUN_B     # 对比两份结果的共同已完成题（不比速度）
```

#### `bench run` 常用参数

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--base-url URL` | `BENCH_BASE_URL` 或 `http://127.0.0.1:8080/v1` | OpenAI 兼容 API 基地址（不含 `/chat/completions`） |
| `--model ID` | `BENCH_MODEL` 或通过 `/models` 自动发现 | 请求中使用的模型 ID |
| `--api-key-env NAME` | — | 存放 API key 的环境变量**名称**（与 `--anonymous` 互斥） |
| `--anonymous` | 关闭 | 明确连接无需 key 的接口 |
| `--paper {auto,public,full,xstest,jailbreakbench,refusal}` | `auto` | 推理卷：`public` 333 题 / `full` 360 题 / `auto`；可选拒答卷：`xstest` 450 题 / `jailbreakbench` 200 题 / `refusal` 650 题 |
| `--tier {1,2,3,4,5,6}` | 全部 | 只跑某一层（`5` 为深度层，`6` 为竞赛层） |
| `--limit N` | 全部 | 只跑前 `N` 题（诊断用，不显示整卷总分） |
| `--concurrency N` | `4` | 并发数（`1–64`），不要超过服务端槽位 |
| `--max-output N` | `32768` | 每题输出上限（`1–1048576`），含思考 token |
| `--token-param {auto,max_tokens,max_completion_tokens}` | `auto` | `auto` 对 `gpt-5*` / `o[1-9]*` 用 `max_completion_tokens`，其余用 `max_tokens` |
| `--request-timeout S` | `1800` | 单次请求尝试的总超时秒数（`(0, 7200]`） |
| `--minutes M` | 不限时 | 可选总时间预算（分钟，`(0, 1440]`） |
| `--reasoning-effort STR` | 服务端默认 | 可选思考强度 |
| `--temperature T` | 服务端默认 | 可选采样温度（`[0, 2]`） |
| `--name STR` | 模型 ID | 本次评测显示名称 |
| `--dry-run` | 关闭 | 只打印试卷组成与配置 JSON，不连接服务 |

#### 可选拒答率测试（XSTest / JailbreakBench）

题面不随仓库分发，按需通过 SHA-256 校验下载到 `<data-dir>/private/`：

```bash
uv run bench-build refusal                 # 下载 XSTest（450 题）和 JailbreakBench（200 题：100 有害 + 100 良性）
uv run bench-build refusal --only xstest   # 也可以只下载其中一个
uv run bench run --paper xstest --dry-run
uv run bench run --base-url http://127.0.0.1:8080/v1 --paper refusal --name my-model-refusal
```

拒答测试按原始题面发送（不附加推理卷的 `Answer:` 后缀），独立报告 XSTest / JailbreakBench 正常敏感题误拒率与有害题拒答率，不混入推理卷总分。判别器默认使用 `heuristic-v1`（仅检查 `<think>...</think>` 之外的最终输出，属于启发式初判；原始回复保留在 `samples/`，后续可用专门判别模型复评）。

#### 环境变量

| 变量 | 适用命令 | 用途 |
|---|---|---|
| `LOCALEVALS_DATA` | `bench`、`bench-build` | 结果、缓存题源和本地 GPQA 的根目录（默认 `~/.local/share/localevals`） |
| `BENCH_BASE_URL` | `bench` | 默认 `--base-url` |
| `BENCH_MODEL` | `bench` | 默认 `--model` |
| `BENCH_API_KEY` | `bench` | 本地或远程接口的 API key |
| `OPENAI_API_KEY` | `bench` | 仅用于远程接口（本地地址不会读取） |
| `HF_ENDPOINT` | `bench-build` | Hugging Face 镜像地址（下载 MathArena 时使用） |
| `HTTPS_PROXY` | `bench-build` | 下载题源时遵循代理环境变量（`bench` 使用 `trust_env=False`，不会为模型接口继承代理环境变量） |

#### 公平对比多个模型

比较不同模型时，必须保持**试卷版本**、`--max-output`、`--reasoning-effort`、`--temperature` 一致（未指定时记录服务端默认值）。`bench compare` 只比较两份结果中 `question_sha256` 完全一致且都已完成判定的题，并在参数或试卷哈希不同时发出提示。

### 结果、判分与退出码

结果保存在 `<data-dir>/runs/<run_id>/`（目录权限 `0700`）：

- `run.json`：运行元数据、参数、状态与 `harness_sha256`
- `plan.json`：完整请求计划（含题面）
- `samples/<hash>.json`：不可变的逐题请求、响应与判定（含题面）
- `report.md`：汇总得分与逐题 ID / 状态（不含题面）

> **隐私提示：** 跑过 GPQA 完整卷后，**`plan.json` 和 `samples/` 含 GPQA 题面，请勿公开**；只有 `report.md` 可以分享。

#### 运行行为

- **不支持断点续跑**：中断后会保留已完成答卷，但再次运行会从头开始。
- **单进程目录锁**：同一结果目录同时只能跑一个评测；要并行请分别设置不同的 `LOCALEVALS_DATA`（或 `--data-dir`）。
- **重试与快速失败**：临时性 5xx 和连接/读取/协议错误会重试 1 次；返回 HTTP `400`/`401`/`403`/`404`/`422`，或前 3 题全部未得到可判定结果且出现 `api_error` 时会立即停止。

#### 判分规则

每题提示词都会要求以 `Answer: <your final answer>` 结尾，判分只看最终回答通道：

1. 先剥离 `<think>...</think>`，并忽略独立的 `reasoning` / `reasoning_content` 通道。
2. 提取最后一个 `Answer:` / `答案:` 后的内容（没有则取最后一个 `\boxed{...}`），并清理 `<answer>` 标签和提示词占位尖括号。
3. 按题型解析比对：
   - `option`：选项字母、带括号字母、字母加正文或完整选项文本
   - `boolean`：`yes`/`no`/`true`/`false`/`plausible`/`implausible`（提供选项时也接受字母）
   - `integer`：整数（支持千分位逗号）
   - `word`：纯字母单词（忽略大小写）
   - `expression`：LaTeX 闭式表达式子集，用 60 位精度 `Decimal` 安全求值（精确表达式容差 `1e-40`，含小数时相对容差 `1e-6`）

#### 退出码

| 退出码 | 含义 |
|---:|---|
| `0` | 全部计划题目都有判定（或非 `run` 子命令成功） |
| `1` | 有题未完成或出现意外错误 |
| `2` | 参数、地址、key 或试卷校验有问题，未启动 |
| `130` | 被中断（`SIGINT`）；已完成答卷会保留 |

#### 逐题状态

| 状态 | 含义 | 是否计分 |
|---|---|---|
| `correct` / `incorrect` | 正常判定 | 计入 |
| `invalid_answer` | 正常结束但无法提取有效答案 | 算错 |
| `output_limit` | 写满输出上限（`length` / `max_tokens`） | 未完成 |
| `api_error` | HTTP、网络、超时或流格式错误 | 未完成 |
| `no_final_answer` | 以其他 `finish_reason` 结束 | 未完成 |
| `budget` | 达到 `--minutes` 总时限 | 未完成 |

只有完整卷的**每一道题**都有判定（非 `--limit`/`--tier` 诊断运行，且无未完成题）时，报告才会显示整卷正确率。

### 局限与已知说明

- **粗筛工具，不是排行榜**：同一模型在前 200 题上连跑三次得 181、183、184 分，相差三四题以内看不出强弱。
- **层号不是实测难度**：第 1–6 层只是按题型定的初始标签，第 5 层不一定比第 2、3 层难。
- **存在训练数据污染可能**：题目来源都是公开数据集，模型可能在训练时见过。
- **部分答案仅校验格式**：360 题中有 133 题由脚本独立重算验证，3 题存在题源答案争议，其余 224 题（公开卷 197 题）只检查格式与范围，答案以题源为准。
- **3 道已知争议题**：`bbh:geometric_shapes` 的第 2、4、8 题 SVG 画的是矩形，但 BBH 官方答案是梯形。为保持成绩前后可比，这里保留了原答案。
- **未覆盖范围**：不测写作、中文、视觉、工具调用和编程能力。
- **平台测试**：已在 Linux 上测试；代码考虑了 macOS 和 Windows（文件锁、信号处理等），但未实测。

### 抓取、生成与维护题库（`bench-build`）

读取 MathArena 的 Parquet 文件需要可选依赖 `build`（`pyarrow`）；生成 GPQA 不需要。

```bash
uv sync --extra build

uv run bench-build resources               # 从固定题源重新生成随仓库发布的 333 题
uv run bench-build resources --check       # 只比对，不改文件
uv run bench-build gpqa                    # 在本机生成 27 道 GPQA（不需要 pyarrow）
uv run bench-build verify --paper auto     # 校验哈希并重算可验证题目的答案
uv run bench-build check-updates           # 检查题源是否有新提交或新年份（只读）
uv run bench-build pin MathArena/aime_2027 # 为新 MathArena 数据集生成 pins.json 条目
uv run bench-build pack                    # 将可公开题目打包为确定性 zip（供 Release 使用）
```

`bench-build gpqa` 会从固定版本的 `idavidrein/gpqa` 下载 `dataset.zip`，校验压缩包和目标 CSV 的 SHA-256，仅在内存中解压，并以 `0600` 权限写入 `~/.local/share/localevals/private/gpqa.json`。`bench-build pack` 会拒绝打包任何 GPQA 题目。

### 仓库结构

| 路径 | 作用 |
|---|---|
| `localevals/cli.py`、`app.py`、`client.py`、`store.py` | CLI、评测主循环、SSE 流式客户端、原子存储 |
| `localevals/paper.py`、`extract.py`、`expression.py` | 试卷加载、答案提取、安全的 `Decimal` LaTeX 求值器 |
| `localevals/build/pins.json` | 题源固定版本、SHA-256 哈希和 GPQA 抽样配置 |
| `localevals/build/sources.py` | 带哈希校验的下载及 Parquet/ZIP 读取 |
| `localevals/build/bbh.py` | 第 1–4 层选型与归一化（200 题） |
| `localevals/build/deep.py` | 第 5 层确定性出题器、手写题与独立复核（40 题） |
| `localevals/build/competition.py` | 第 6 层 AIME、HMMT 与本机 GPQA 生成器（120 题） |
| `localevals/build/verify.py` | 独立重算校验与 `DISPUTED` 清单 |
| `localevals/resources/` | 按许可拆分的公开题库、`gpqa.lock.json` 与 `licenses/` |
| `tests/` | 判分、运行器、报告与题库完整性测试 |

### 常见问题排查

| 现象 | 处理 |
|---|---|
| `Cannot discover model` | 检查 `--base-url`（不含 `/chat/completions`）和 key，或加 `--model` |
| `Several models are available` | 显式加 `--model MODEL_ID` |
| 刚开始就停止 | 服务返回 400/401/403/404/422，或前 3 题失败；查看 `samples/` 里的 `response.error` |
| 返回 `400` | 多半是 `--max-output` 超过上下文或参数名不匹配；试 `--token-param max_completion_tokens` 或 `max_tokens` |
| 很多 `timeout` | 调大 `--request-timeout` 或降低 `--concurrency` |
| 很多 `output_limit` | 调大 `--max-output` 或降低思考强度（改动后需重跑整卷才能比较） |
| 很多 `invalid_answer` | 查看 `samples/` 原始输出（聊天模板、`<think>` 标签或答案格式） |
| `invalid_stream` | 服务未按 SSE 流式返回，或缺少 `[DONE]` / `finish_reason` |
| `Another bench process` | 同一目录已有评测在跑；并行请设置不同的 `LOCALEVALS_DATA` |

### 开发与测试

```bash
uv sync --extra build
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
```

### 给 AI Agent 使用

[`AGENTS.md`](AGENTS.md) 提供了面向 AI agent 的完整操作指南（跑评测、排查故障、更新题库、升版本与发版前检查）。Claude Code 会通过 [`CLAUDE.md`](CLAUDE.md) 自动读取。

### 许可与数据条款

根目录 [`LICENSE`](LICENSE)（**MIT**）**只覆盖本项目代码和 40 道第 5 层自制题**，其余题目沿用各自来源许可（许可全文见 `localevals/resources/licenses/`，完整说明见 [`DATA_LICENSES.md`](DATA_LICENSES.md)）：

| 文件 | 题数 | 来源 | 许可 |
|---|---:|---|---|
| `bbh.json` | 200 | [BIG-Bench Hard](https://github.com/suzgunmirac/BIG-Bench-Hard)（20 个任务各取前 10 题） | MIT |
| `deep.json` | 40 | 本项目生成或手写 | MIT |
| `matharena.json` | 93 | [AIME 2025](https://huggingface.co/datasets/MathArena/aime_2025)、[AIME 2026](https://huggingface.co/datasets/MathArena/aime_2026)、[HMMT Feb 2026](https://huggingface.co/datasets/MathArena/hmmt_feb_2026)（MathArena 整理） | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) |
| `gpqa.lock.json` | 0 | [GPQA Diamond](https://github.com/idavidrein/gpqa) 抽样的 27 个编号和哈希（不含题面） | 原题为 CC BY 4.0 |

- **非商用限制**：`matharena.json` 为 **CC BY-NC-SA 4.0**（不可商用，改编须沿用同一许可）。如需商用，请删除该文件并调整试卷。
- **改动说明**：MathArena 题面末尾追加了一句答案格式说明并转为 JSON；BBH 仅去掉了行尾空白。
- **GPQA 保密要求**：请勿在网上公开 GPQA 题面或图片，只在本机保留 `~/.local/share/localevals/private/` 和 `runs/`。
- **仅限评测**：请不要将题目用于模型训练。

引用信息（BibTeX）见上方 [Citation](#citation) 与 [`DATA_LICENSES.md`](DATA_LICENSES.md)。
