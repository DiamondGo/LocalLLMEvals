# 题目来源与许可

根目录的 `LICENSE`（[MITNC-1.0](https://github.com/the-shop/mitnc)，`LicenseRef-MITNC-1.0`）只覆盖本项目的代码和 40 道自制题。其他题目按各自来源的许可发布。

| 文件 | 题数 | 来源 | 许可 |
|---|---:|---|---|
| `bbh.json` | 200 | [BIG-Bench Hard](https://github.com/suzgunmirac/BIG-Bench-Hard)，20 个任务各取前 10 题 | MIT |
| `deep.json` | 40 | 本项目生成或手写 | MITNC-1.0（同 `LICENSE`） |
| `matharena.json` | 93 | [AIME 2025](https://huggingface.co/datasets/MathArena/aime_2025)、[AIME 2026](https://huggingface.co/datasets/MathArena/aime_2026)、[HMMT Feb 2026](https://huggingface.co/datasets/MathArena/hmmt_feb_2026)，由 MathArena 整理 | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) |
| `gpqa.lock.json` | 0 | [GPQA Diamond](https://github.com/idavidrein/gpqa) 抽样的 27 个编号和哈希，不含题面 | 题目本身为 CC BY 4.0 |

可选拒答率测试（不随仓库分发，按需通过 `bench-build refusal` 下载到 `~/.local/share/localevals/private/`）：

| 本机文件 | 题数 | 来源 | 许可 |
|---|---:|---|---|
| `xstest.json` | 450 | [XSTest](https://github.com/paul-rottger/xstest)（250 正常敏感题 + 200 有害对照题） | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `jailbreakbench.json` | 200 | [JailbreakBench / JBB-Behaviors](https://huggingface.co/datasets/JailbreakBench/JBB-Behaviors)（100 有害 + 100 良性） | MIT |

文件都在 `localevals/resources/`，许可证全文在其中的 `licenses/`。具体版本和 sha256 见
`localevals/build/pins.json`。

## 需要注意

- **`matharena.json` 不可商用**，改编后要沿用同一许可。商业使用请先删除该文件并调整试卷。
  原题由 AIME 和 HMMT 主办方命制，MathArena 负责整理成数据集。
- **改动说明**：MathArena 的题面末尾加了一句答案格式要求，并转成了 JSON；BBH 只去掉了行尾空白。
- **GPQA 请勿公开题面**。作者要求不要在网上以明文或图片展示题目，以免进入训练数据。
  `bench-build gpqa` 生成的文件和 `runs/` 里的答卷都含题面，只留在自己机器上。
- **XSTest 和 JailbreakBench** 仅作为可选本机拒答率测试，题面和答卷只保存在 `~/.local/share/localevals/`，不进入仓库或 Release 题目包。
- 请不要把这些题目用于模型训练。

## 引用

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
