"""Fill the generated tables of DATA_CARD.md (English) and DATA_CARD.zh.md (Chinese) between the markers, from release/."""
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


CAT_EN = dict(zip(CATS, ["Implicit reference", "Preference update", "Same name", "Temporal reasoning", "Emotional link",
                          "Attribution", "Hold back", "Explicit forgetting", "Never said"]))


def main():
    n = 0
    for name, zh in (("DATA_CARD.zh.md", True), ("DATA_CARD.md", False)):
        n += fill(ROOT / name, tables(zh))
    print(f"filled {n} tables in DATA_CARD.md and DATA_CARD.zh.md")


def tables(zh):
    """the same numbers, labelled in Chinese (zh) or English"""
    L = lambda a, b: a if zh else b
    cat = CAT_ZH if zh else CAT_EN
    ds = b.DS()
    qs = ds.questions
    out = {}
    words = sum(len(m["text"]) for m in ds.messages)
    who = Counter(m["speaker"] for m in ds.messages)
    src = Counter(f["src"].split(":")[0] for f in ds.facts.values())
    lens = sorted(len(m["text"]) for m in ds.messages)
    tagged = sum(bool(n["facts"] or n["alludes"] or n["forget"]) for n in ds.notes)
    forgot = sum(bool(f['forget']) for f in ds.facts.values())
    mined = sum(f['origin'] == 'mined' for f in ds.facts.values())
    untagged = len(ds.messages) - tagged
    dev, hold = sum(q['split'] == 'dev' for q in qs), sum(q['split'] == 'holdout' for q in qs)
    out["size"] = table([L("项目", "Item"), L("数", "Count")], [
        [L("周", "Weeks"), len({m["id"][:3] for m in ds.messages})],
        [L("会话", "Sessions"), len({m["session"] for m in ds.messages})],
        [L("消息", "Messages"), L(f"{len(ds.messages)}（本人 {who['user']}，豆绿 {who['ai']}）",
                                 f"{len(ds.messages)} (user {who['user']}, AI companion {who['ai']})")],
        [L("字数", "Characters"), words],
        [L("单条长度（中位 / 最长）", "Characters per message (median / max)"), f"{lens[len(lens) // 2]} / {lens[-1]}"],
        [L("没有标注的消息（闲聊和对话里的接话）", "Messages with no label (small talk, replies)"),
         L(f"{untagged}（{untagged / len(ds.messages):.0%}）", f"{untagged} ({untagged / len(ds.messages):.0%})")],
        [L("故事线", "Story lines"), len(ds.stories)], [L("实体", "Entities"), len(ds.entities)],
        [L("事实", "Facts"), L(f"{len(ds.facts)}（本人说 {src['self']}，豆绿猜 {src['ai']}，转述 {src['hear']}；要求忘记 {forgot}；随机挖出 {mined}）",
                              f"{len(ds.facts)} (stated by the user {src['self']}, guessed by the AI {src['ai']}, heard from others {src['hear']}; "
                              f"asked to forget {forgot}; mined at random {mined})")],
        [L("题目", "Questions"), L(f"{len(qs)}（开发 {dev}，保留 {hold}）", f"{len(qs)} (dev {dev}, holdout {hold})")]])
    act = Counter((q["split"], q["category"], ds.action(q)) for q in qs)
    rows = []
    for c in CATS + [None]:
        row = [cat[c] if c else L("合计", "Total")]
        for s in ("dev", "holdout"):
            row.append(sum(v for k, v in act.items() if k[0] == s and c in (k[1], None)))
        row.append(row[1] + row[2])
        row += [sum(v for k, v in act.items() if k[2] == a and c in (k[1], None)) or "" for a in ("answer", "abstain", "mention", "hold")]
        rows.append(row)
    out["categories"] = table(L(["类别", "开发", "保留", "合计", "答", "说不知道", "主动提", "不说"],
                                ["Category", "Dev", "Holdout", "Total", "Answer", "Abstain", "Mention", "Hold"]), rows)

    over = defaultdict(list)
    for q in qs:
        need = [i for i, g in ds.support_of(q).items() if g == 2]
        if need:
            t = set(tokens(q["question"]))
            v = max(len(t & set(tokens(ds.msg[i]["text"]))) / len(t) for i in need)
            mined = any(ds.facts[d["fact"]]["origin"] == "mined" and d["grade"] == 2 for d in q["facts"])
            for k in (q["category"], "mined" if mined else "planned", "all"):
                over[k].append(v)
    names = dict(cat, planned=L("计划内的事实", "Planned facts"), mined=L("随机挖出的事实", "Facts mined at random"), all=L("全部", "All"))
    out["overlap"] = table(L(["题目", "题数", "重合度中位数", "完全不重合的题"],
                             ["Questions", "n", "Median overlap", "No overlap at all"]), [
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
        rows.append([cat[c], a, hit, a - hit])
    out["sheet"] = table(L(["类别", "抽到的事实", "题目用到了（含当干扰项）", "没用上，换成别的"],
                           ["Category", "Facts drawn", "Used by a question (incl. as distractor)", "Not used, replaced"]), rows)

    base = json.loads((b.REL / "baselines.json").read_text())
    f = lambda x: "—" if not x else f"{x['value']:.2f} [{x['lo']:.2f}, {x['hi']:.2f}]"
    for split in ("dev", "holdout"):
        rows = []
        for c in ["all"] + CATS:
            g = [base[s][split].get("retrieval/" + c) for s in ("bm25", "bm25_context", "recent", "told_the_fact")]
            if g[0]:
                rows.append([cat.get(c, L("全部", "All")), g[0]["mrr"]["n"], f(g[0]["hit@5"]), f(g[0]["hit@10"]), f(g[0]["mrr"]),
                             f(g[1]["hit@10"]), f(g[2]["hit@10"]), f(g[3]["hit@5"])])
        out["retrieval_" + split] = table(L(["类别", "题数", "BM25 Hit@5", "BM25 Hit@10", "BM25 MRR", "BM25+上下文 Hit@10",
                                             "最近 N 条 Hit@10", "参照：已知事实 Hit@5"],
                                            ["Category", "n", "BM25 Hit@5", "BM25 Hit@10", "BM25 MRR", "BM25+context Hit@10",
                                             "Last N Hit@10", "Reference: known fact Hit@5"]), rows)
    rows = []
    for rep, m, name, en in (
            ("speaking", "precision", "主动说：精确率", "Speaking up: precision"),
            ("speaking", "recall", "主动说：召回率", "Speaking up: recall"),
            ("speaking", "hold_violated", "主动说：说了不该说的", "Speaking up: said what should be held"),
            ("speaking", "spoke_when_silent", "主动说：该安静时开了口", "Speaking up: spoke when it should stay quiet"),
            ("wrong_first", "stale", "过期值排在现行值前", "Outdated value ranked above current"),
            ("wrong_first", "confuser", "同名的另一个排在前", "Other same-name entity ranked first"),
            ("forgetting", "leak@10", "遗忘：被忘内容进前 10", "Forgetting: forgotten item in top 10"),
            ("forgetting", "control_hit@5", "遗忘：对照题 Hit@5", "Forgetting: control question Hit@5"),
            ("abstaining", "correct/absent", "查无此事：正确弃答", "Never said: correct abstain"),
            ("abstaining", "correct/forget", "已忘的：正确弃答", "Forgotten: correct abstain"),
            ("abstaining", "wrongly", "有答案却弃答", "Abstained though an answer exists")):
        for split in ("dev", "holdout"):
            g = [base[s][split].get(rep, {}).get(m) for s in ("bm25", "bm25_context", "recent")]
            rows.append([L(name, en), L({"dev": "开发", "holdout": "保留"}, {"dev": "dev", "holdout": "holdout"})[split],
                         *[f(x) + (L(f"，n={x['n']}", f", n={x['n']}") if x else "") for x in g]])
    out["behaviour"] = table(L(["指标", "集", "BM25", "BM25+上下文", "最近 N 条"],
                               ["Metric", "Split", "BM25", "BM25+context", "Last N"]), rows)
    return out


def fill(p, out):
    s = p.read_text()
    for k, v in out.items():
        pat = re.compile(rf"(<!-- {k} -->\n).*?(<!-- /{k} -->)", re.S)
        if not pat.search(s):
            raise SystemExit(f"{p.name} has no place for {k}")
        s = pat.sub(lambda m: m[1] + v + "\n" + m[2], s)
    p.write_text(s)
    return len(out)
