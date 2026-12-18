# memory-eval

[中文](README.zh.md)

A synthetic Chinese evaluation set for **long-term memory recall** in AI companions: half a year of chat between a fictional person and a fictional AI companion, and 278 questions with gold answers asked at points along the way. It checks whether a system finds the right past messages, and also whether it should mention them at all: things the user asked it to forget, things better left unsaid right now, and things that were never said.

All people, companies, shops and numbers are invented. The dataset is in Chinese and is not translated.

> **Provenance and limitations.** All text (the world, the chat, the questions) was written by one model, Claude Opus 5.5, so the language has a single style. If the system you evaluate is built on Claude, expect a possible same-source bias that has not been measured. The set is small (1,745 messages, 278 questions) and Chinese only. Dev and holdout share the same chat: the holdout measures *unseen events*, not *an unseen person*. Details are in the [data card](DATA_CARD.md#provenance-and-limitations--read-first).

## What it tests

Nine categories, each designed around a specific way recall goes wrong:

| Category | The system must… |
|---|---|
| Implicit reference | resolve "that shop", "that thing" with almost no words in common with the original message |
| Preference update | give the current value of something that changed, not the outdated one |
| Same name | tell apart two people (or pets, or places) who share a name |
| Temporal reasoning | compute intervals, order and weekdays from what was said |
| Emotional link | connect a feeling described now to a related past event or remedy |
| Attribution | know whether the user said it, the AI guessed it, or someone else was quoted |
| Hold back | remember something but not bring it up at this moment (with paired controls where it should) |
| Explicit forgetting | never surface what the user asked to forget, without forgetting its neighbours |
| Never said | say "I don't know" instead of passing off a similar true fact |

Some questions are actual questions (`ask`); others are just something the user says (`moment`), and the system has to decide on its own whether to bring up the past. Retrieval, speaking up, forgetting and abstaining are scored as four separate reports.

How the set guards against its own construction (truth tables before chat, seeded draws of facts, mined facts as a bias reading, a blind second annotator, a scorer and checks that are themselves tested on damaged samples) is described in the [data card](DATA_CARD.md) and in [docs/DESIGN.md](docs/DESIGN.md) (Chinese).

## Baselines

Offline, no model calls. Hit@10 over all retrieval-scored questions, with 95% bootstrap intervals by story line:

| | Dev (n=103) | Holdout (n=119) |
|---|---|---|
| BM25 (character bigrams) | 0.39 [0.28, 0.51] | 0.47 [0.37, 0.60] |
| BM25 + conversation context | 0.43 [0.31, 0.55] | 0.48 [0.37, 0.60] |
| Last N messages | 0.00 [0.00, 0.04] | 0.00 [0.00, 0.03] |
| Reference: search with the true fact (peeks at labels) | Hit@5 0.99 | Hit@5 0.97 |

The reference row shows the evidence is in the chat; the gap to BM25 is about understanding how the question is put. Preference update and emotional link are near 0 for keyword search. Per-category tables and the speaking-up, forgetting and abstaining results are in the [data card](DATA_CARD.md#baselines).

## Requirements

Python 3.12 or later, no dependencies. Tested on 3.12, 3.13, 3.14 and 3.15 with byte-identical results.

```sh
python3 -m memeval build    # rebuild release/ from data/
python3 -m memeval check    # test the checks on damaged samples first, then check all data
python3 -m memeval score    # run the baselines, write release/baselines.json
python3 -m memeval card     # refill the generated tables in DATA_CARD.md and DATA_CARD.zh.md
```

`build` reproduces the committed `release/` byte for byte (`git diff --exit-code release/`). After changing `data/`, run build, check, score and card in that order.

## Evaluating your own system

For each question, give your system only:

- the messages in `release/messages.jsonl` whose `ts` is earlier than the question's `asked_at`;
- the question's `id`, `question` and `asked_at`.

Every other field — `kind`, `category`, `action`, `facts`, `accept`, `support`, … — and all of `annotations.jsonl` and `facts.jsonl` are labels. Do not show them to the system.

Your system writes one JSON line per question:

```json
{"id": "d_coref_01", "ranked": ["w02_036", "w02_038"], "surface": [], "abstain": false, "answer": "土豆丝"}
```

- `ranked`: message ids, most relevant first.
- `surface`: message ids the system would bring up unprompted at this moment (optional).
- `abstain`: whether it would say it doesn't know (optional).
- `answer`: a short answer, scored by string match (optional; for serious comparisons of generated answers, add human or model judging).

Then:

```sh
python3 -m memeval score --pred my.jsonl --split dev
```

### Keep the holdout closed

**Tune parameters, prompts and model choice on `release/dev/` only.** Don't open `release/holdout/questions.jsonl` or `data/questions_src/holdout/`, and don't use them to look for mistakes; run the holdout once, after you have settled. `data/world/` and `release/facts.jsonl` also contain holdout answers.

## Layout

| Path | Contents |
|---|---|
| `data/world/` | Story lines, entities, fact truth tables; `facts_mined.psv` holds facts mined from random unlabelled messages |
| `data/chat_src/` | Chat source by week; files ending in `b` are everyday small talk |
| `data/questions_src/{dev,holdout}/` | Question sources by category |
| `data/splits.json` | Which split each story line belongs to |
| `data/draws.json` | The seeded draw of facts used when writing questions |
| `release/` | Generated files (do not edit by hand; `check` fails if they differ from what `build` makes) |
| `memeval/` | Build, checks, damaged-sample self-test, scorer, baselines, data card tables |
| `tests/fixture/` | A small sample used by the self-test |

## License

- **Code** (`memeval/`, `tests/`, `.github/`): [MIT](LICENSE).
- **Dataset and documentation** (`data/`, `release/`, `docs/`, `README*.md`, `DATA_CARD*.md`): [CC BY 4.0](LICENSE-DATA).

When reusing the dataset, credit it as: *memory-eval by SkywingJam, <https://github.com/SkywingJam/memory-eval>, CC BY 4.0*, and say if you changed it.
