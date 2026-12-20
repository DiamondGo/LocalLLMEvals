# Agent 操作指南

分两部分：[一、运行评测](#一运行评测)和[二、更新题库](#二更新题库)。所有命令都在仓库根目录运行。

**任何时候都不要公开 GPQA 题面**：不要写进仓库、提交信息、issue、日志、测试或对话。
跑过完整卷后，`runs/` 里的 `plan.json` 和 `samples/` 含题面，只有 `report.md` 可以分享。

# 一、运行评测

## 1. 准备

```bash
uv sync
uv run bench-build gpqa        # 补齐 360 题；不补就是 333 题公开卷
uv run bench run --dry-run     # 确认题数，不连接模型
```

开始前先弄清这些，查不到再问用户：

- **服务地址和模型名**。地址写到 `/v1` 为止，不带 `/chat/completions`。
- **key**。用环境变量 `BENCH_API_KEY` 传，不要写在命令行参数、文件或回复里。
- **服务是否正被别人使用**。整卷会长时间占用模型，有人在用就先问用户什么时候跑。
- **是否收费**。在线接口要先告诉用户可能产生费用，得到同意再跑整卷。
- **服务端的并发槽位和上下文长度**。`--concurrency` 不要超过槽位，`--max-output` 加题目长度不能超过单个请求的上下文。

不要为了评测擅自重启服务、切换模型或改服务端配置。

## 2. 先试 4 题

```bash
uv run bench run --base-url http://127.0.0.1:8080/v1 --limit 4 --name check
```

确认退出码是 0，4 题都有判定，没有"答案格式无效"。

## 3. 跑整卷

```bash
uv run bench run --base-url http://127.0.0.1:8080/v1 --name 模型-量化-设置 \
  --concurrency 4 --max-output 131072 --request-timeout 5400
```

- **放到后台运行并保存输出**。耗时取决于模型速度和思考长度，从几分钟到几小时都有可能。
  可以按进度行 `[n/360]` 估算，但第 6 层的题明显更慢，而且各层是交替出题的，层内题目用完后剩下的全是第 6 层，
  所以后半程会变慢。
- **不支持断点续跑。** 中断后已完成的答卷会保留，但再次运行会从头开始。
- 同一结果目录同一时间只能跑一个评测。要并行就给每个评测设不同的 `LOCALEVALS_DATA`。
- `--request-timeout` 至少要够写满输出上限：`max-output ÷ 单请求每秒 token 数`，再留些余量。

### 对比多个模型时

以下各项必须相同，否则差异不能归因于模型：试卷版本、`--max-output`、`--reasoning-effort`、`--temperature`。
温度等参数没指定时用的是服务端默认值，各服务可能不同，要记录下来。

## 4. 判断结果

| 退出码 | 含义 |
|---:|---|
| 0 | 全部题目都有判定 |
| 1 | 有题没完成，或出现意外错误 |
| 2 | 参数、地址、key 或试卷有问题，没有开始 |
| 130 | 被中断 |

| 每题状态 | 含义 | 计分 |
|---|---|---|
| `correct` / `incorrect` | 正常判定 | 计入 |
| `invalid_answer` | 答完了，但读不出答案 | 算错 |
| `output_limit` | 写满上限还没答完 | 未完成 |
| `api_error` | 请求失败或超时 | 未完成 |
| `no_final_answer` | 以其他原因结束 | 未完成 |
| `budget` | 到了 `--minutes` 限制 | 未完成 |

只有全部题目都有判定时才显示整卷正确率。**有未完成的题就不要自己算一个总分**，要写明"完成 x 题，答对 y 题"。

```bash
uv run bench list
uv run bench report RUN_ID
uv run bench compare RUN_A RUN_B
```

## 5. 排查

| 现象 | 处理 |
|---|---|
| `Cannot discover model` | 检查地址和 key；接口没有 `/models` 就加 `--model` |
| `Several models are available` | 加 `--model` |
| 刚开始就停止 | 服务返回 400/401/403/404/422，或前 3 题全部失败。看 `samples/` 里的 `response.error` |
| 返回 400 | 多半是 `--max-output` 超过上下文，或参数名不对。试 `--token-param max_completion_tokens` 或 `max_tokens` |
| 很多 `timeout` | 调大 `--request-timeout` 或降低并发 |
| 很多 `output_limit` | 调大 `--max-output`，或降低思考强度。改了设置就要重跑整卷才能比较 |
| 很多 `invalid_answer` | 看 `samples/` 里的原始输出：是聊天模板或思考标签有问题，还是判分器不认识这种写法 |
| `invalid_stream` | 服务没有按 SSE 流式返回，或缺少结束标记 |
| `Another bench process` | 同一目录已有评测在跑。先确认是谁启动的，不要直接结束别人的进程 |

## 6. 向用户报告

写清：模型和量化、推理引擎版本、试卷版本和题数、答对多少、未完成多少及原因、输出上限、思考和采样设置。
相差三四题以内要说明"看不出强弱"。没测过的不要推测，例如写作、中文和工具调用能力。

# 二、更新题库

只有换题源、加题或改判分时才需要这部分。

## 必须遵守

1. **仓库里只能有 GPQA 的编号和哈希**（`gpqa.lock.json`）。生成的题目在
   `~/.local/share/localevals/private/`，不要搬进仓库。
2. **不要手改 `localevals/resources/*.json`。** 改生成代码或 `pins.json`，再运行 `bench-build resources`。
3. **不要为了通过检查而改检查。** 重算结果和标准答案不同时，先人工读题判断谁对。不要按题号凑数，
   也不要直接把题目加进 `DISPUTED`；确认是题源答案有问题才加，并在 README 写明。
4. **内容变了就升版本**，见下文。
5. **不要执行模型输出或题源里的代码。** 算式只能用 `expression.evaluate()` 或 `calc.calculate()`，不要用 `eval()`。
6. **新题源先核对许可**，再更新 `DATA_LICENSES.md`。许可不允许再分发的，按 GPQA 的方式处理：只提交哈希，本机生成。

## 开始前

```bash
uv sync --extra build
uv run bench-build resources --check   # 应全部显示"一致"
uv run bench-build verify
uv run bench-build check-updates       # 只报告，不改文件
uv run pytest -q
```

这一步就有不一致的话，先查清原因，不要在上面继续改。

## 常见任务

### 加入新一年的 AIME 或 HMMT

1. `uv run bench-build pin MathArena/aime_2027`，核对输出末尾的许可。
2. 把条目**追加**到 `pins.json` 的 `matharena` 末尾。题号按顺序累计，插到中间会让旧题号错位。
3. `uv run bench-build resources --only matharena`。
4. 若提示 `HMMT gold is not readable`，看是哪一种：
   - 只是新的 LaTeX 写法：扩展 `expression.py`，并在 `tests/test_grading.py` 加上正例和反例。
   - 答案不是单个数值，例如有两个解：判分器不支持。在该条目加 `"skip": [题号]` 跳过，并告诉用户。

   例如 HMMT 2025 的第 10 题有两个解，第 17 题含阶乘，目前都要跳过：`"skip": [10, 17]`。

换掉旧年份也可以，但旧成绩会失去可比性，需要在 README 说明。

### 题源有新版本

MathArena 用 `pin` 取得新的 `revision` 和 `sha256` 再替换。BBH 先改 `revision`，再逐个文件计算：

```bash
curl -sfL https://raw.githubusercontent.com/suzgunmirac/BIG-Bench-Hard/REVISION/bbh/TASK.json | sha256sum
```

然后用 `git diff` 看题面和答案改了什么，确认是修正而不是内容被替换。

### 增减 BBH 任务

1. 在 `bbh.py` 同步修改 `COUNTS`、`CATEGORIES`、`TIERS`、`DOMAINS`。
2. 在 `pins.json` 的 `bbh.files` 加上该任务的 sha256，计算命令同上。
3. 报 `Unreviewed answer format` 时，先确定怎么判分，再扩展 `normalize()`。`word_sorting`、
   `dyck_languages` 的答案是自由文本，目前没有判分方式。
4. 能算出答案的任务，在 `verify.py` 的 `RECOMPUTE` 加一个只看题面的重算函数。

### 加第 5 层题目

1. 在 `deep.py` 写出题函数，加到 `DEEP_BUILDERS` 的**末尾**。各函数共用一个随机数序列，插到中间会改变后面的题。
2. 同步 `EXPECTED_DEEP`。
3. 在 `deep.verify()` 加复核分支，算法要和出题代码不同，并确认答案唯一。
4. 答案只用选项、是非或整数。

### 换一批 GPQA 题

改 `pins.json` 里 `gpqa` 的 `seed` 或 `quota`，运行 `uv run bench-build gpqa --update-lock`，只提交 `gpqa.lock.json`。

### 修改判分

在 `tests/test_grading.py` 加入真实出现过的写法，正例和反例都要有。用改动前后的代码重判已保存的
`samples/`，逐条看变化是否合理。只改判分不用升试卷版本，但要在提交说明里写明，因为旧报告不会自动重判。

## 升版本

题目增删、改题面或改答案时：

1. 改 `paper.py` 的 `PAPER_VERSION`，例如 `reasoning390-v5`。
2. 在 `cli.py` 的 `PAPER_NOTES` 加一行，保留旧版本，这样旧报告仍能显示说明。
3. 更新 `tests/test_questions.py` 的题数和重算题数断言，以及 README、`DATA_LICENSES.md` 里的数字。
4. 把 `DATA_LICENSES.md` 复制为 `localevals/resources/README.md`，题目包会用到。
5. 升 `pyproject.toml` 和 `localevals/__init__.py` 的版本号。

`bench compare` 只比较题面和答案哈希相同的题，所以没改动的题仍能跨版本比较。

## 完成前检查

```bash
uv run bench-build resources --check
uv run bench-build gpqa
uv run bench-build verify --paper full
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
git status --short          # 不应出现 gpqa.json、dataset.zip、runs/
```

向用户报告时说明：增删了哪些题、多少题能重算答案、多少题只能依赖题源、旧成绩是否还可比。
