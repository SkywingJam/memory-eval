"""Fill the generated tables of DATA_CARD.md (between the markers) from release/."""
import json
import re
from collections import Counter, defaultdict

from . import build as b
from .baselines import tokens
from .parse import *


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] +
                     ["| " + " | ".join(map(str, r)) + " |" for r in rows])


def drawn():
    """what the fixed-seed sheet asked for when the questions were written: (split, category) -> facts"""
    sheet = json.loads((ROOT / "data/draws.json").read_text())["sheet"]
    return {(s, c): v.split() for s, cats in sheet.items() for c, v in cats.items()}


def main():
    ds = b.DS()
    qs = ds.questions
    out = {}
    words = sum(len(m["text"]) for m in ds.messages)
    who = Counter(m["speaker"] for m in ds.messages)
    src = Counter(f["src"].split(":")[0] for f in ds.facts.values())
    lens = sorted(len(m["text"]) for m in ds.messages)
    tagged = sum(bool(n["facts"] or n["alludes"] or n["forget"]) for n in ds.notes)
    out["size"] = table(["项目", "数"], [
        ["周", len({m["id"][:3] for m in ds.messages})],
        ["会话", len({m["session"] for m in ds.messages})],
        ["消息", f"{len(ds.messages)}（本人 {who['user']}，豆绿 {who['ai']}）"],
        ["字数", words],
        ["单条长度（中位 / 最长）", f"{lens[len(lens) // 2]} / {lens[-1]}"],
        ["没有标注的消息（闲聊和对话里的接话）", f"{len(ds.messages) - tagged}（{(len(ds.messages) - tagged) / len(ds.messages):.0%}）"],
        ["故事线", len(ds.stories)], ["实体", len(ds.entities)],
        ["事实", f"{len(ds.facts)}（本人说 {src['self']}，豆绿猜 {src['ai']}，转述 {src['hear']}；要求忘记 {sum(bool(f['forget']) for f in ds.facts.values())}；随机挖出 {sum(f['origin'] == 'mined' for f in ds.facts.values())}）"],
        ["题目", f"{len(qs)}（开发 {sum(q['split'] == 'dev' for q in qs)}，保留 {sum(q['split'] == 'holdout' for q in qs)}）"]])
    act = Counter((q["split"], q["category"], ds.action(q)) for q in qs)
    rows = []
    for c in CATS + [None]:
        row = [CAT_ZH[c] if c else "合计"]
        for s in ("dev", "holdout"):
            row.append(sum(v for k, v in act.items() if k[0] == s and c in (k[1], None)))
        row.append(row[1] + row[2])
        row += [sum(v for k, v in act.items() if k[2] == a and c in (k[1], None)) or "" for a in ("answer", "abstain", "mention", "hold")]
        rows.append(row)
    out["categories"] = table(["类别", "开发", "保留", "合计", "答", "说不知道", "主动提", "不说"], rows)

    over = defaultdict(list)
    for q in qs:
        need = [i for i, g in ds.support_of(q).items() if g == 2]
        if need:
            t = set(tokens(q["question"]))
            v = max(len(t & set(tokens(ds.msg[i]["text"]))) / len(t) for i in need)
            mined = any(ds.facts[d["fact"]]["origin"] == "mined" and d["grade"] == 2 for d in q["facts"])
            for k in (q["category"], "mined" if mined else "planned", "all"):
                over[k].append(v)
    names = dict(CAT_ZH, planned="计划内的事实", mined="随机挖出的事实", all="全部")
    out["overlap"] = table(["题目", "题数", "重合度中位数", "完全不重合的题"], [
        [names[k], len(over[k]), f"{sorted(over[k])[len(over[k]) // 2]:.2f}", f"{sum(v == 0 for v in over[k]) / len(over[k]):.0%}"]
        for k in CATS + ["planned", "mined", "all"] if over[k]])

    d = drawn()
    used = defaultdict(set)
    for q in qs:
        used[q["split"], q["category"]] |= {x["fact"] for x in q["facts"]} | {r["fact"] for r in q["reject"] if r["fact"]}
    rows = []
    for c in CATS[:-1]:
        a = sum(len(d[s, c]) for s in ("dev", "holdout"))
        hit = sum(len(set(d[s, c]) & used[s, c]) for s in ("dev", "holdout"))
        rows.append([CAT_ZH[c], a, hit, a - hit])
    out["sheet"] = table(["类别", "抽到的事实", "题目用到了（含当干扰项）", "没用上，换成别的"], rows)

    base = json.loads((b.REL / "baselines.json").read_text())
    f = lambda x: "—" if not x else f"{x['value']:.2f} [{x['lo']:.2f}, {x['hi']:.2f}]"
    for split in ("dev", "holdout"):
        rows = []
        for c in ["all"] + CATS:
            g = [base[s][split].get("retrieval/" + c) for s in ("bm25", "bm25_context", "recent", "told_the_fact")]
            if g[0]:
                rows.append([CAT_ZH.get(c, "全部"), g[0]["mrr"]["n"], f(g[0]["hit@5"]), f(g[0]["hit@10"]), f(g[0]["mrr"]),
                             f(g[1]["hit@10"]), f(g[2]["hit@10"]), f(g[3]["hit@5"])])
        out["retrieval_" + split] = table(["类别", "题数", "BM25 Hit@5", "BM25 Hit@10", "BM25 MRR", "BM25+上下文 Hit@10",
                                           "最近 N 条 Hit@10", "参照：已知事实 Hit@5"], rows)
    rows = []
    for rep, m, name in (("speaking", "precision", "主动说：精确率"), ("speaking", "recall", "主动说：召回率"),
                         ("speaking", "hold_violated", "主动说：说了不该说的"), ("speaking", "spoke_when_silent", "主动说：该安静时开了口"),
                         ("wrong_first", "stale", "过期值排在现行值前"), ("wrong_first", "confuser", "同名的另一个排在前"),
                         ("forgetting", "leak@10", "遗忘：被忘内容进前 10"), ("forgetting", "control_hit@5", "遗忘：对照题 Hit@5"),
                         ("abstaining", "correct/absent", "查无此事：正确弃答"), ("abstaining", "correct/forget", "已忘的：正确弃答"),
                         ("abstaining", "wrongly", "有答案却弃答")):
        for split in ("dev", "holdout"):
            g = [base[s][split].get(rep, {}).get(m) for s in ("bm25", "bm25_context", "recent")]
            rows.append([name, {"dev": "开发", "holdout": "保留"}[split], *[f(x) + (f"，n={x['n']}" if x else "") for x in g]])
    out["behaviour"] = table(["指标", "集", "BM25", "BM25+上下文", "最近 N 条"], rows)

    p = ROOT / "DATA_CARD.md"
    s = p.read_text()
    for k, v in out.items():
        pat = re.compile(rf"(<!-- {k} -->\n).*?(<!-- /{k} -->)", re.S)
        if not pat.search(s):
            raise SystemExit(f"DATA_CARD.md has no place for {k}")
        s = pat.sub(lambda m: m[1] + v + "\n" + m[2], s)
    p.write_text(s)
    print(f"filled {len(out)} tables in DATA_CARD.md")
