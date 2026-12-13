"""Sources -> release/. Also the split and the fact sampling sheet."""
import datetime as dt
import json
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from .parse import *

REL = ROOT / "release"


class DS:
    """The whole dataset in memory; checks and tests work on this."""

    def __init__(self, data=ROOT / "data"):
        self.stories = {r["id"]: dict(r, cats=r["cats"].split()) for r in read_psv(data / "world/stories.psv")}
        self.entities = {r["id"]: dict(r, alias=r["alias"].split("/")) for r in read_psv(data / "world/entities.psv")}
        self.facts = {}
        for name in ("facts.psv", "facts_mined.psv"):
            p = data / "world" / name
            for r in read_psv(p) if p.exists() else []:
                if r["id"] in self.facts:
                    raise SourceError(f"duplicate fact {r['id']}")
                r["anchor"] = [a for a in r["anchor"].split("/") if a]
                r["origin"] = "mined" if name == "facts_mined.psv" else "planned"
                self.facts[r["id"]] = r
        self.messages, self.notes = read_chat(data / "chat_src")
        sp = data / "splits.json"
        self.splits = json.loads(sp.read_text()) if sp.exists() else {}
        self.questions = []
        for split in ("dev", "holdout"):
            for q in read_questions(data / "questions_src" / split):
                q["split"] = split
                self.questions.append(q)
        self.questions.sort(key=lambda q: (q["split"], CATS.index(q["category"]) if q["category"] in CATS else 99,
                                           q["asked_at"], q["story"], q["src"]))
        count = Counter()
        for q in self.questions:
            k = (q["split"], q["category"])
            count[k] += 1
            q["id"] = f"{'d' if q['split'] == 'dev' else 'h'}_{q['category']}_{count[k]:02d}"
        self.index()

    def index(self):
        self.msg = {m["id"]: m for m in self.messages}
        self.note = {n["id"]: n for n in self.notes}
        self.support, self.allude, self.forgot = defaultdict(list), defaultdict(list), {}
        for n in self.notes:
            for f in n["facts"]:
                self.support[f].append(n["id"])
            for f in n["alludes"]:
                self.allude[f].append(n["id"])
            for f in n["forget"]:
                self.forgot[f] = n["id"]

    def before(self, ids, ts):
        return [i for i in ids if i in self.msg and self.msg[i]["ts"] < ts]

    def support_of(self, q):
        """message id -> grade, only what was said before the question

        Grade 2 is kept for messages that settle the matter: said by the fact's own source (the user; for a
        guess, the AI) and, when the accepted answer is literally in some of them, containing it. Echoes by
        the other side and half of the story are grade 1.
        """
        out = {}
        for d in q["facts"]:
            if not d["grade"]:
                continue
            who = "ai" if self.facts[d["fact"]]["src"] == "ai" else "user"
            got = self.before(self.support[d["fact"]], q["asked_at"])
            own = [i for i in got if self.msg[i]["speaker"] == who]
            if q["kind"] == "ask" and not q["compute"] and q["category"] != "attribution":
                own = [i for i in own if any(all(p in self.msg[i]["text"] for p in alt) for alt in q["accept"])] or own
            for i in got:
                out[i] = max(out.get(i, 0), d["grade"] if i in own else 1)
            # a passing or past-tense mention that still names the thing is helpful, not necessary
            for i in self.before(self.allude[d["fact"]], q["asked_at"]):
                if any(a in self.msg[i]["text"] for a in self.facts[d["fact"]]["anchor"]):
                    out.setdefault(i, 1)
        return out

    def action(self, q):
        if q["kind"] == "moment":
            return "mention" if any(d.get("surface") == "say" for d in q["facts"]) else "hold"
        return "answer" if q["facts"] else "abstain"


def dump(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def release_question(ds, q):
    sup = ds.support_of(q)
    bad = {}
    for r in q["reject"]:
        if r["fact"] and r["why"] in ("stale", "confuser", "forgotten", "guess", "hearsay"):
            for i in ds.before(ds.support[r["fact"]], q["asked_at"]):
                if i not in sup:
                    bad[i] = r["why"]
    return dict(id=q["id"], split=q["split"], category=q["category"], story=q["story"],
                origin="mined" if any(ds.facts[d["fact"]]["origin"] == "mined" and d["grade"] == 2 for d in q["facts"]) else "planned",
                asked_at=q["asked_at"], kind=q["kind"], question=q["question"], action=ds.action(q),
                facts=q["facts"], accept=q["accept"], reject=q["reject"], support=sup, distractors=bad,
                compute=q["compute"], asof=q["asof"], why=q["why"])


def build(rel=REL):
    """Write the release files from the sources; `stale` builds into a scratch directory to compare."""
    ds = DS()
    dump(rel / "messages.jsonl", ds.messages)
    dump(rel / "annotations.jsonl", ds.notes)
    dump(rel / "entities.jsonl", ds.entities.values())
    learned = []
    for f in ds.facts.values():
        s = ds.support[f["id"]]
        learned.append(dict(f, learned_at=ds.msg[s[0]]["ts"] if s else None, messages=s,
                            alluded_in=ds.allude[f["id"]], forget_message=ds.forgot.get(f["id"])))
    dump(rel / "facts.jsonl", learned)
    for split in ("dev", "holdout"):
        dump(rel / split / "questions.jsonl",
             [release_question(ds, q) for q in ds.questions if q["split"] == split])
    (rel / "splits.json").write_text(json.dumps(ds.splits, ensure_ascii=False, indent=1) + "\n")
    if rel == REL:
        print(f"{len(ds.messages)} messages, {len(ds.facts)} facts, {len(ds.questions)} questions -> release/")
    return ds


def stale():
    """Release files that differ from what the sources build: edited by hand, or the sources changed since."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        build(tmp)
        made = sorted(p.relative_to(tmp) for p in tmp.rglob("*") if p.is_file())
        return [str(p) for p in made if not (REL / p).exists() or (REL / p).read_bytes() != (tmp / p).read_bytes()]


def make_split():
    """Assign stories to dev/holdout before any question exists. Balance per category, fixed seed."""
    ds = DS()
    ids = sorted(i for i in ds.stories if i.startswith("S"))
    r = rng("split")
    best = None
    for _ in range(20000):
        dev = set(r.sample(ids, round(len(ids) * 0.45)))
        c, t = Counter(), Counter()
        for i in ids:
            for k in ds.stories[i]["cats"]:
                t[k] += 1
                c[k] += i in dev
        cost = sum((c[k] / t[k] - 0.45) ** 2 for k in t)
        if best is None or cost < best[0]:
            best = (cost, dev)
    out = {i: "dev" if i in best[1] else "holdout" for i in ids}
    # stories mined from random messages came later: their own draw, so the first one stays as it was
    late = sorted(i for i in ds.stories if i.startswith("M"))
    dev = set(rng("split mined").sample(late, round(len(late) * 0.45)))
    out.update({i: "dev" if i in dev else "holdout" for i in late})
    (ROOT / "data/splits.json").write_text(json.dumps(out, indent=1) + "\n")
    print(Counter(out.values()), "cost", round(best[0], 4))


def sheet(per_cat=26):
    """Draw which facts to ask about, per category and split, with a fixed seed."""
    ds = DS()
    cats = [c for c in CATS if c != "absent"]
    for split, share in (("dev", 0.45), ("holdout", 0.55)):
        print(f"\n## {split}")
        mine = [s for s in sorted(ds.stories) if ds.splits[s] == split]
        for c in cats + ["absent"]:
            r = rng("sheet", split, c)
            pool = [s for s in mine if c == "absent" or c in ds.stories[s]["cats"]]
            want, picks = round(per_cat * share), []
            by = {s: [f for f in ds.facts if ds.facts[f]["story"] == s] for s in pool}
            for s in by:
                r.shuffle(by[s])
            while len(picks) < want and any(by.values()):
                r.shuffle(pool)
                for s in pool:
                    if by[s] and len(picks) < want:
                        picks.append(by[s].pop())
            print(f"{c} ({len(picks)}):", " ".join(picks))


def review(k=20, draw=1):
    """Questions drawn at random, with their evidence, for reading by eye."""
    ds = DS()
    for q in rng("review", draw).sample(ds.questions, k):
        print(f"\n[{q['id']}] {q['src']} {q['asked_at'][:16]} {q['kind']} -> {ds.action(q)}\n  Q: {q['question']}")
        print("  ok:", q["accept"], " wrong:", [(r["text"], r["why"]) for r in q["reject"]], q["absent_terms"] or "")
        for d in q["facts"]:
            print("  fact", d["fact"], d["grade"], d.get("surface", ""), d.get("reason") or "", ds.facts[d["fact"]]["text"])
        for i, g in ds.support_of(q).items():
            print(f"    {g} {i} {ds.msg[i]['ts'][:16]} {ds.msg[i]['speaker']}: {ds.msg[i]['text']}")


def mine(k=40):
    """Untagged messages by the user, drawn at random: raw material for the mined questions."""
    ds = DS()
    pool = [m for m in ds.messages if m["speaker"] == "user" and len(m["text"]) >= 14
            and not any(ds.note[m["id"]][x] for x in ("facts", "alludes", "forget"))]
    for m in sorted(rng("mine").sample(pool, min(k, len(pool))), key=lambda m: m["ts"]):
        print(m["id"], m["ts"][:16], m["text"])
