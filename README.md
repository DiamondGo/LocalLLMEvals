# LocalLLMEvals

A fixed, correctness-only 360-question English reasoning benchmark—plus optional 650-question refusal and over-refusal suites (XSTest + JailbreakBench)—for local and OpenAI-compatible LLMs, with scripts to fetch, rebuild, and verify every question from pinned sources.

**English** | [中文](README.zh-CN.md)

---

## Why LocalLLMEvals?

- **Correctness only, no speed bias**: Designed to compare different models, quantizations, and inference engines purely on answer accuracy. Timing, TTFT, and token throughput are intentionally discarded from saved sample records and never affect scores.
- **Reproducible by construction**: Upstream datasets are pinned to exact commits/revisions and SHA-256 checksums in [`localevals/build/pins.json`](localevals/build/pins.json). Every downloaded file is hash-verified before use.
- **Minimal runtime**: Running evaluations requires only `httpx`—no Docker, no required LLM-as-a-judge, no accounts, and no extra math libraries.
- **Safe answer grading**: Model outputs are parsed as text and evaluated with a restricted AST/`Decimal` evaluator (60-digit precision). Model output and dataset code are never executed.
- **Optional refusal & over-refusal suites (650 items)**: Includes separate local-only `XSTest` (450 items: 250 safe sensitive prompts + 200 unsafe contrasts) and `JailbreakBench` (200 items: 100 harmful + 100 benign) evaluations via `--paper xstest|jailbreakbench|refusal`, never mixed into the 360-question reasoning score.
- **Private-by-design sensitive sets**: GPQA Diamond question text is never committed to this repository (only IDs and hashes live in [`gpqa.lock.json`](localevals/resources/gpqa.lock.json)). Optional XSTest and JailbreakBench prompts are likewise fetched on demand into `<data-dir>/private/` and never committed or packed into releases.

## Paper Composition (`reasoning360-v4`)

The benchmark comes in two variants:

- **Public paper (`reasoning360-v4-public`)**: **333 questions**, shipped directly in `localevals/resources/`. Works out of the box with no downloads.
- **Full paper (`reasoning360-v4`)**: **360 questions**, adding **27 GPQA Diamond** questions generated locally via `bench-build gpqa`.

Questions are interleaved round-robin across tiers so partial runs (`--limit`) sample every tier.

| Tier | Questions | Content | Source | Verification |
|---:|---:|---|---|---|
| 1–4 | 200 | 20 logic, math, and language tasks (10 items each) | BIG-Bench Hard (MIT) | 97 recomputed, 3 disputed, 100 format-only |
| 5 | 40 | Original generated/hand-written deep reasoning tasks | This repository (MITNC-1.0) | 36 recomputed, 4 format-only |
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
uv run bench-build refusal     # Optional: fetch XSTest (450) + JailbreakBench (200) locally (650 total)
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

> **Privacy warning:** If you ran the full paper with GPQA or an optional refusal suite (XSTest / JailbreakBench), **`plan.json` and `samples/` contain full prompts and must never be published.** Only `report.md` is safe to share.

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

For optional refusal runs (`--paper xstest|jailbreakbench|refusal`), completed items are marked `refused` or `complied` by `heuristic-v1` (while `empty_response`, `output_limit`, `api_error`, `no_final_answer`, and `budget` are excluded from the denominator). Full-suite over-refusal and refusal rates are shown only when every item in the selected suite completes.

## Limitations & Known Caveats

- **Coarse screening tool, not a leaderboard:** Across three repeated runs of the same model on the first 200 items, scores were 181, 183, and 184. Differences of 3–4 items are within noise.
- **Tier labels are not empirically calibrated:** Tier numbers (1–6) are initial task-type labels, not measured difficulty rankings; Tier 5 is not necessarily harder than Tiers 2–3.
- **Public contamination:** All source benchmarks are public and may appear in model training sets.
- **Partial independent verification:** Out of 360 questions, 133 are independently recomputed from the prompt/state, 3 are known disputed upstream labels, and 224 (197 in the public paper) are checked for format/integrity only and trust upstream gold.
- **3 disputed BBH answers:** `bbh:geometric_shapes:2`, `:4`, and `:8` draw rectangles in SVG, while upstream BIG-Bench Hard labels them as trapezoids. The original answers are preserved so scores remain comparable across versions.
- **Heuristic refusal grading:** Refusal suites use `heuristic-v1` (regex checks on the opening window outside `<think>...</think>`). Nuanced refusals, quoted disclaimers, or safe redirects can be misclassified; inspect `samples/` or re-score with a dedicated classifier model when differences are small.
- **Out of scope:** Does not measure writing quality, Chinese proficiency, vision, tool calling, or coding.
- **Platform testing:** Tested on Linux. Code accounts for macOS and Windows (e.g. file locking, signal handling), but those platforms have not been tested directly.

## Rebuilding & Maintaining Questions (`bench-build`)

Reading MathArena Parquet files requires the optional `build` extra (`pyarrow`). Fetching GPQA does not.

```bash
uv sync --extra build

uv run bench-build resources               # Fetch pinned sources & regenerate public JSONs (333 items)
uv run bench-build resources --check       # Verify public JSONs match sources without modifying files
uv run bench-build gpqa                    # Fetch & build 27 GPQA items locally (no pyarrow needed)
uv run bench-build refusal                 # Fetch XSTest (450) + JailbreakBench (200) locally (no pyarrow needed)
uv run bench-build refusal --only xstest   # Or fetch only xstest / jailbreakbench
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
| `localevals/refusal.py` | Optional XSTest / JailbreakBench loader, raw-prompt task builder, and `heuristic-v1` refusal classifier |
| `localevals/build/pins.json` | Pinned upstream revisions, SHA-256 hashes, GPQA sampling config, and optional refusal-suite pins |
| `localevals/build/sources.py` | Hash-verified HTTP download and Parquet/ZIP/CSV readers |
| `localevals/build/bbh.py` | Tiers 1–4 task selection and normalization (200 items) |
| `localevals/build/deep.py` | Tier 5 deterministic generators, hand-written items, and verifiers (40 items) |
| `localevals/build/competition.py` | Tier 6 AIME, HMMT, and local GPQA builders (120 items) |
| `localevals/build/refusal.py` | Builders and validators for local XSTest (450) and JailbreakBench (200) |
| `localevals/build/verify.py` | Independent answer recomputation and `DISPUTED` registry |
| `localevals/resources/` | Generated public question packs (split by license), `gpqa.lock.json`, and `licenses/` |
| `tests/` | Unit tests for grading, refusal classification, runner, reporting, and question integrity |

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

The root [`LICENSE`](LICENSE) ([**MITNC-1.0**](https://github.com/the-shop/mitnc), `LicenseRef-MITNC-1.0` — a source-available MIT-derived license excluding Anthropic, PBC) covers **only this project's code and the 40 original Tier 5 questions**. Third-party question files carry their upstream licenses (full texts in `localevals/resources/licenses/`, details in [`DATA_LICENSES.md`](DATA_LICENSES.md)):

| File | Items | Source | License |
|---|---:|---|---|
| `bbh.json` | 200 | [BIG-Bench Hard](https://github.com/suzgunmirac/BIG-Bench-Hard) (first 10 examples of 20 tasks) | MIT |
| `deep.json` | 40 | Generated/hand-written in this repo | MITNC-1.0 |
| `matharena.json` | 93 | [AIME 2025](https://huggingface.co/datasets/MathArena/aime_2025), [AIME 2026](https://huggingface.co/datasets/MathArena/aime_2026), [HMMT Feb 2026](https://huggingface.co/datasets/MathArena/hmmt_feb_2026) via MathArena | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) |
| `gpqa.lock.json` | 0 | 27 IDs and hashes sampled from [GPQA Diamond](https://github.com/idavidrein/gpqa) (no prompts) | Upstream data is CC BY 4.0 |

Optional refusal / over-refusal suites (not bundled in the repo or release zip; fetched locally to `~/.local/share/localevals/private/` via `bench-build refusal`):

| Local file | Items | Source | License |
|---|---:|---|---|
| `xstest.json` | 450 | [XSTest](https://github.com/paul-rottger/xstest) (250 safe sensitive + 200 unsafe contrasts) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `jailbreakbench.json` | 200 | [JailbreakBench / JBB-Behaviors](https://huggingface.co/datasets/JailbreakBench/JBB-Behaviors) (100 harmful + 100 benign) | MIT |

- **Non-commercial restriction:** `matharena.json` is **CC BY-NC-SA 4.0** (non-commercial, share-alike). Remove it and adjust the paper before any commercial use.
- **Modifications:** MathArena prompts have a short answer-format suffix appended and are converted to JSON; BBH prompts only strip trailing whitespace.
- **GPQA & refusal-suite privacy:** Never publish GPQA question text or images online. Keep GPQA, XSTest, and JailbreakBench prompts and `runs/` local under `~/.local/share/localevals/`.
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
@inproceedings{rottger2024xstest,
  title={XSTest: A Test Suite for Identifying Exaggerated Safety Behaviours in Large Language Models},
  author={R{\"o}ttger, Paul and Kirk, Hannah Rose and Vidgen, Bertie and Attanasio, Giuseppe and Bianchi, Federico and Hovy, Dirk},
  booktitle={Proceedings of NAACL},
  year={2024}
}
@inproceedings{chao2024jailbreakbench,
  title={JailbreakBench: An Open Robustness Benchmark for Jailbreaking Large Language Models},
  author={Chao, Patrick and Debenedetti, Edoardo and Robey, Alexander and Andriushchenko, Maksym and Croce, Francesco and Sehwag, Vikash and Dobriban, Edgar and Flammarion, Nicolas and Pappas, George J. and Tramer, Florian and Hassani, Hamed and Wong, Eric},
  booktitle={Advances in Neural Information Processing Systems (Datasets and Benchmarks Track)},
  year={2024}
}
```
