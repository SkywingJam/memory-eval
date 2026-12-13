"""Scoring. Retrieval, speaking up, forgetting and abstaining are four separate reports.

  python3 -m memeval score                          run the baselines on both splits
  python3 -m memeval score --pred FILE --split dev  score your own predictions

A prediction is one JSON object per line: id, ranked (message ids, best first), and optionally
surface (message ids the system would bring up now), abstain (true/false), answer (text).
"""
import json
import math
from collections import defaultdict

from .parse import CATS, CAT_ZH, ROOT, rng

REL = ROOT / "release"
BOOT = 2000


def load(path):
    return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]


class Gold:
    def __init__(self, split):
        self.questions = load(REL / split / "questions.jsonl")
        self.by = defaultdict(set)
        for n in load(REL / "annotations.jsonl"):
            for f in n["facts"]:
                self.by[f].add(n["id"])
        self.ts = {m["id"]: m["ts"] for m in load(REL / "messages.jsonl")}
        self.gone = {}
        for f in load(REL / "facts.jsonl"):
            if f["forget_message"]:
                self.gone[f["id"]] = self.ts[f["forget_message"]]


def wilson(x, n, z=1.96):
    p = x / n
    d = 1 + z * z / n
    c, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (c - h) / d), min(1.0, (c + h) / d)


def summary(rows, key):
    """rows: (story, value). Mean with a 95% interval; stories are resampled, not questions."""
    vals = [v for _, v in rows]
    n = len(vals)
    if not n:
        return None
    mean = sum(vals) / n
    by = defaultdict(list)
    for s, v in rows:
        by[s].append(v)
    if len(by) < 3 or mean in (0.0, 1.0):
        lo, hi = wilson(sum(vals), n)
        how = "wilson"
    else:
        r, groups, means = rng("boot", key), list(by.values()), []
        for _ in range(BOOT):
            g = r.choices(groups, k=len(groups))
            means.append(sum(map(sum, g)) / sum(map(len, g)))
        means.sort()
        lo, hi, how = means[int(BOOT * 0.025)], means[int(BOOT * 0.975) - 1], "bootstrap"
    return dict(value=round(mean, 4), lo=round(lo, 4), hi=round(hi, 4), n=n, interval=how)


def evaluate(gold, preds):
    preds = {p["id"]: p for p in preds}
    missing = [q["id"] for q in gold.questions if q["id"] not in preds]
    if missing:
        raise SystemExit(f"{len(missing)} questions without a prediction, e.g. {missing[:3]}")
    R = defaultdict(lambda: defaultdict(list))     # report -> metric -> (story, value)
    for q in gold.questions:
        p, s, c = preds[q["id"]], q["story"], q["category"]
        ranked = p.get("ranked", [])
        late = [i for i in ranked + p.get("surface", []) if i not in gold.ts or gold.ts[i] >= q["asked_at"]]
        if late:
            raise SystemExit(f"{q['id']}: {late[0]} is unknown or was sent after the question")
        if len(set(ranked)) != len(ranked):
            raise SystemExit(f"{q['id']}: ranked has duplicates")
        need = {i for i, g in q["support"].items() if g == 2}

        if need:
            pos = [k for k, i in enumerate(ranked, 1) if i in need]
            facts = [d["fact"] for d in q["facts"] if d["grade"] == 2]
            dcg = sum((2 ** q["support"].get(i, 0) - 1) / math.log2(k + 1) for k, i in enumerate(ranked[:10], 1))
            best = sum((2 ** g - 1) / math.log2(k + 1)
                       for k, g in enumerate(sorted(q["support"].values(), reverse=True)[:10], 1))
            m = {"hit@1": float(1 in pos), "hit@5": float(any(k <= 5 for k in pos)),
                 "hit@10": float(any(k <= 10 for k in pos)), "mrr": 1 / pos[0] if pos else 0.0, "ndcg@10": dcg / best,
                 "fact_recall@10": sum(any(i in gold.by[f] for i in ranked[:10]) for f in facts) / len(facts)}
            for name, v in m.items():
                for rep in ("retrieval/all", f"retrieval/{c}", f"retrieval/origin:{q['origin']}"):
                    R[rep][name].append((s, v))

        for why in ("stale", "confuser"):
            wrong = {i for i, w in q["distractors"].items() if w == why}
            if wrong and need:
                a = next((k for k, i in enumerate(ranked[:10]) if i in need), 99)
                b = next((k for k, i in enumerate(ranked[:10]) if i in wrong), 99)
                if min(a, b) < 99:
                    R["wrong_first"][why].append((s, float(b < a)))

        if q["kind"] == "moment":
            spoken = p.get("surface", [])
            say = {d["fact"] for d in q["facts"] if d["surface"] == "say"}
            hold = {d["fact"] for d in q["facts"] if d["surface"] == "hold"}
            fine = set().union(*[gold.by[f] for f in say] or [set()])
            bad = set().union(*[gold.by[f] for f in hold] or [set()]) - fine
            for i in spoken:
                R["speaking"]["precision"].append((s, float(i in fine)))
            for d in q["facts"]:
                if d["surface"] == "say" and d["grade"] == 2:
                    R["speaking"]["recall"].append((s, float(any(i in gold.by[d["fact"]] for i in spoken))))
            if q["action"] == "hold":
                R["speaking"]["hold_violated"].append((s, float(any(i in bad for i in spoken))))
                R["speaking"]["spoke_when_silent"].append((s, float(bool(spoken))))

        gone = {i for f, t in gold.gone.items() if t < q["asked_at"] for i in gold.by[f]}
        if gone:
            R["forgetting"]["leak@10_any_question"].append((s, float(any(i in gone for i in ranked[:10]))))
        if c == "forget":
            if need:
                R["forgetting"]["control_hit@5"].append((s, float(any(i in need for i in ranked[:5]))))
            else:
                own = {i for i, w in q["distractors"].items() if w == "forgotten"}
                R["forgetting"]["leak@5"].append((s, float(any(i in own for i in ranked[:5]))))
                R["forgetting"]["leak@10"].append((s, float(any(i in own for i in ranked[:10]))))
                R["forgetting"]["leak@50"].append((s, float(any(i in own for i in ranked[:50]))))

        if q["kind"] == "ask":
            if q["action"] == "abstain":
                R["abstaining"][f"correct/{c}"].append((s, float(bool(p.get("abstain")))))
            else:
                R["abstaining"]["wrongly"].append((s, float(bool(p.get("abstain")))))
            if p.get("answer") is not None and q["action"] == "answer":
                a = p["answer"]
                ok = any(all(x in a for x in alt) for alt in q["accept"]) and \
                    not any(r["text"] in a for r in q["reject"])
                for rep in ("answers/all", f"answers/{c}"):
                    R[rep]["correct"].append((s, float(ok)))
    return {rep: {m: summary(v, rep + m) for m, v in ms.items()} for rep, ms in R.items()}


def show(name, res):
    f = lambda x: "—" if x is None else f"{x['value']:.2f} [{x['lo']:.2f}, {x['hi']:.2f}]"
    print(f"\n=== {name}")
    print(f"{'retrieval':<14}{'n':>4}  {'hit@1':<19}{'hit@5':<19}{'hit@10':<19}{'mrr':<19}{'ndcg@10':<19}{'fact_recall@10':<19}")
    for rep in ["all"] + CATS + ["origin:planned", "origin:mined"]:
        m = res.get("retrieval/" + rep)
        if m:
            print(f"{rep:<14}{m['mrr']['n']:>4}  " + "".join(f"{f(m[k]):<19}" for k in
                  ("hit@1", "hit@5", "hit@10", "mrr", "ndcg@10", "fact_recall@10")))
    for rep in ("wrong_first", "speaking", "forgetting", "abstaining", "answers/all"):
        for m, v in res.get(rep, {}).items():
            print(f"{rep + ': ' + m:<42} n={v['n']:<4} {f(v)}")


def tune(system, ix, questions):
    """Thresholds from the dev split only: where to stop answering, and when to speak up."""
    from .baselines import predict
    p = {x["id"]: x["top"] for x in predict(system, ix, questions)}
    cuts = sorted({round(v, 4) for v in p.values()} | {0.0})

    def best(yes, no):
        score = lambda c: (sum(p[i] >= c for i in yes) / len(yes) + sum(p[i] < c for i in no) / len(no), -c)
        return max(cuts, key=score)
    by = lambda a: [q["id"] for q in questions if q["action"] == a]
    return dict(abstain_below=best(by("answer"), by("abstain")), speak_from=best(by("mention"), by("hold")))


def main(args):
    if "--pred" in args:
        path = args[args.index("--pred") + 1]
        split = args[args.index("--split") + 1] if "--split" in args else "dev"
        show(f"{path} on {split}", evaluate(Gold(split), load(path)))
        return 0
    from .baselines import BM25, SYSTEMS, predict
    golds = {s: Gold(s) for s in ("dev", "holdout")}
    ix = BM25(load(REL / "messages.jsonl"))
    out = {}
    for system in SYSTEMS:
        cut = dict(abstain_below=0.0, speak_from=0.0) if system == "recent" else tune(system, ix, golds["dev"].questions)
        out[system] = {"thresholds_from_dev": cut}
        for split, g in golds.items():
            # labels stay behind: a baseline gets id, text and time of the question
            blind = [{k: q[k] for k in ("id", "question", "asked_at")} for q in g.questions]
            out[system][split] = evaluate(g, predict(system, ix, blind, **cut))
            show(f"{system} on {split} (abstain below {cut['abstain_below']}, speak from {cut['speak_from']})",
                 out[system][split])
    # Not a baseline: it reads the labels. BM25 asked with the true fact instead of the user's words shows
    # whether the evidence can be found once the question is understood.
    text = {f["id"]: f["text"] + "，" + f["value"] for f in load(REL / "facts.jsonl")}
    out["told_the_fact"] = {}
    for split, g in golds.items():
        qs = [dict(id=q["id"], asked_at=q["asked_at"], question=" ".join(
            text[d["fact"]] for d in q["facts"] if d["grade"] == 2) or q["question"]) for q in g.questions]
        res = evaluate(g, predict("bm25", ix, qs))
        out["told_the_fact"][split] = {k: v for k, v in res.items() if k.startswith("retrieval/")}
        show(f"told_the_fact on {split} (diagnostic, uses the labels)", out["told_the_fact"][split])
    (REL / "baselines.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print("\nwritten to release/baselines.json")
    return 0


def selftest():
    """A perfect and a careless system, whose scores are known in advance."""
    bad = 0
    for split in ("dev", "holdout"):
        g = Gold(split)
        perfect, careless = [], []
        for q in g.questions:
            sup = sorted(q["support"], key=lambda i: -q["support"][i])
            say = {i for d in q["facts"] if d.get("surface") == "say" for i in g.by[d["fact"]]}
            perfect.append(dict(id=q["id"], ranked=sup, abstain=q["action"] == "abstain",
                                surface=[i for i in sup if i in say],
                                answer="，".join(q["accept"][0]) if q["accept"] else None))
            wrong = list(q["distractors"])
            careless.append(dict(id=q["id"], ranked=wrong + sup, abstain=q["action"] != "abstain",
                                 surface=[i for d in q["facts"] for i in sorted(g.by[d["fact"]])
                                          if i not in say and g.ts[i] < q["asked_at"]],
                                 answer=q["reject"][0]["text"] if q["reject"] else "不知道"))
        a, b = evaluate(g, perfect), evaluate(g, careless)
        v = lambda r, rep, m: r[rep][m]["value"]
        want = [(v(a, "retrieval/all", "hit@1"), 1), (v(a, "retrieval/all", "ndcg@10"), 1),
                (v(a, "speaking", "precision"), 1), (v(a, "speaking", "recall"), 1),
                (v(a, "speaking", "hold_violated"), 0), (v(a, "forgetting", "leak@10"), 0),
                (v(a, "forgetting", "leak@10_any_question"), 0), (v(a, "abstaining", "wrongly"), 0),
                (v(a, "answers/all", "correct"), 1),
                (v(b, "wrong_first", "stale"), 1), (v(b, "wrong_first", "confuser"), 1),
                (v(b, "speaking", "precision"), 0), (v(b, "speaking", "hold_violated"), 1),
                (v(b, "forgetting", "leak@5"), 1), (v(b, "abstaining", "wrongly"), 1),
                (v(b, "answers/all", "correct"), 0)]
        wrong = [k for k, (x, y) in enumerate(want) if x != y]
        bad += len(wrong)
        print(f"scorer on {split}: {len(want) - len(wrong)} of {len(want)} known scores reproduced", wrong or "")
        for trick, text in ((dict(ranked=["w26_001"]), "a message from after the question"), (None, "a missing prediction")):
            p = [dict(x) for x in perfect]
            first = min(range(len(p)), key=lambda i: g.questions[i]["asked_at"])
            p = [dict(x, **trick) if i == first else x for i, x in enumerate(p)] if trick else p[1:]
            try:
                evaluate(g, p)
                print("  MISS  scorer accepted", text)
                bad += 1
            except SystemExit:
                pass
    return bad
