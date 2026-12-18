# memory-eval

[English](README.md)

长期记忆召回的合成评测集：一个虚构的人和一个虚构的 AI 伙伴半年的聊天，加上 278 道带标准答案的题。人物、公司、店铺和数字都是编的。

> **来源和局限：** 全部文本由同一个模型（Claude Opus 5.5）写成，文风单一；评测基于 Claude 的系统时可能有同源偏差，没测过大小；规模小、只有中文；开发集和保留集共用同一份聊天，测的是“没见过的事”，不是“没见过的人”。

规模、基线成绩、偏差和局限见 [DATA_CARD.zh.md](DATA_CARD.zh.md)，类别定义和判定规则见 [docs/DESIGN.md](docs/DESIGN.md)。

## 命令

只要 Python 3.12 以上（在 3.12 和 3.15 上跑过，结果相同），不装任何依赖。

```sh
python3 -m memeval build    # 从 data/ 重新生成 release/
python3 -m memeval check    # 先拿坏样本验证检查本身，再查全部数据
python3 -m memeval score    # 跑基线，写 release/baselines.json
```

`build` 的结果和仓库里的逐字节相同（`git diff --exit-code release/`）。改了 `data/` 之后依次跑 build、check、score、card。

## 评自己的系统

给系统的输入：`release/messages.jsonl` 里时间早于 `asked_at` 的消息，加上题目的 `id`、`question`、`asked_at`。其他字段和 `annotations.jsonl`、`facts.jsonl` 是标注，不能给系统看。

系统输出一行一题：

```json
{"id": "d_coref_01", "ranked": ["w02_036", "w02_038"], "surface": [], "abstain": false, "answer": "土豆丝"}
```

`ranked` 按相关度排；`surface` 是此刻会主动说出来的；后三项可以不给。然后：

```sh
python3 -m memeval score --pred my.jsonl --split dev
```

题目只有一部分是在提问（`ask`），另一部分是本人随口说的一句话（`moment`），系统要自己判断该不该接上往事。`kind` 也是标注，别给系统。

## 保留集

**调参、改提示词、选模型时只用 `release/dev/`。** `release/holdout/questions.jsonl` 和 `data/questions_src/holdout/` 不打开、不拿来挑错，定稿后跑一次。`data/world/` 和 `release/facts.jsonl` 也含保留集的答案。

## 目录

| 路径 | 内容 |
|---|---|
| `data/world/` | 故事线、实体、事实真值；`facts_mined.psv` 是从聊天里随机挖出的 |
| `data/chat_src/` | 按周的聊天原稿，`b` 结尾的是日常片段 |
| `data/questions_src/{dev,holdout}/` | 按类别的题目原稿 |
| `data/splits.json` | 故事线属于哪个集 |
| `release/` | 生成物 |
| `memeval/` | 生成、检查、坏样本自测、评分、基线 |
| `tests/fixture/` | 给自测用的小样例 |

## 许可证

- **代码**（`memeval/`、`tests/`、`.github/`）：[MIT](LICENSE)。
- **数据和文档**（`data/`、`release/`、`docs/`、`README*.md`、`DATA_CARD*.md`）：[CC BY 4.0](LICENSE-DATA)。

转用数据时请注明：*memory-eval，SkywingJam，<https://github.com/SkywingJam/memory-eval>，CC BY 4.0*；改动过的要说明。
