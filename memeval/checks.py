"""Every automatic check. Each returns a list of (check, where, problem)."""
import re
from collections import Counter, defaultdict

from .build import DS
from .parse import *

WEEKDAYS = "一二三四五六日"
CN = {c: i for i, c in enumerate("零一二三四五六七八九")}


def cn2int(s):
    if s.isdigit():
        return int(s)
    if "十" in s:
        a, _, b = s.partition("十")
        return (CN[a] if a else 1) * 10 + (CN[b] if b else 0)
    return CN.get(s, -1) if len(s) == 1 else -1


NUM = r"(\d{1,2}|[一二三四五六七八九十]{1,3})"
DATE = re.compile(NUM + r"月" + NUM + r"[号日]")


def msg_day(m):
    t = dt.datetime.fromisoformat(m["ts"])
    return t.date() - dt.timedelta(days=1) if t.hour < 5 else t.date()


def date_words(text, d):
    """All days a message's date words can point to."""
    out = []
    for word, off in (("今天", 0), ("今晚", 0), ("今早", 0), ("刚刚", 0), ("刚才", 0), ("昨天", -1), ("昨晚", -1),
                      ("前天", -2), ("明天", 1), ("后天", 2), ("大后天", 3)):
        if word in text:
            out.append(d + dt.timedelta(days=off))
    for pre, w in re.findall(r"(上上|下下|上|下|这)?(?:个)?(?:周|星期)([一二三四五六日天])", text):
        base = d - dt.timedelta(days=d.weekday()) + dt.timedelta(days=WEEKDAYS.index(w.replace("天", "日")))
        shift = {"上上": -14, "上": -7, "下": 7, "下下": 14, "这": 0}.get(pre)
        out += [base + dt.timedelta(days=s) for s in ([shift] if shift is not None else (-7, 0, 7))]
    for a, b in DATE.findall(text):
        try:
            out.append(dt.date(2025, cn2int(a), cn2int(b)))
        except ValueError:
            pass
    return out


def grams(s):
    s = re.sub(r"[\W_]+", "", s.lower())
    return {s[i:i + 2] for i in range(len(s) - 1)}


def asof(q):
    return day(q["asof"]) or day(q["asked_at"][:10])


def valid(f, d):
    return (not f["from"] or day(f["from"]) <= d) and (not f["to"] or d < day(f["to"]))


# ---------------------------------------------------------------- ids and times

def ids_times(ds):
    out, add = [], lambda w, p: out.append(("ids_times", w, p))
    seen, last = set(), ""
    for m in ds.messages:
        if m["id"] in seen:
            add(m["id"], "duplicate message id")
        seen.add(m["id"])
        if m["ts"] <= last:
            add(m["id"], f"time not after the previous message ({m['ts']})")
        last = m["ts"]
        d = msg_day(m)
        if not START <= d <= END:
            add(m["id"], f"outside the 26 weeks: {d}")
        elif (d - START).days // 7 + 1 != int(m["id"][1:3]):
            add(m["id"], f"{d} is not in week {m['id'][1:3]}")
    for n in ds.notes:
        for f in n["facts"] + n["alludes"] + n["forget"]:
            if f not in ds.facts:
                add(n["id"], f"unknown fact {f}")
        for e in n["entities"]:
            if e not in ds.entities:
                add(n["id"], f"unknown entity {e}")
    for f in ds.facts.values():
        if f["story"] not in ds.stories:
            add(f["id"], f"unknown story {f['story']}")
        if f["subj"] not in ds.entities:
            add(f["id"], f"unknown entity {f['subj']}")
        if f["next"] and f["next"] not in ds.facts:
            add(f["id"], f"unknown successor {f['next']}")
        for k in ("date", "from", "to", "forget"):
            try:
                day(f[k])
            except ValueError:
                add(f["id"], f"{k}: no such date {f[k]}")
                return out
        if f["from"] and f["to"] and f["from"] >= f["to"]:
            add(f["id"], "ends before it starts")
        n = ds.facts.get(f["next"]) if f["next"] else None
        if n and n["from"] and f["to"] and n["from"] < f["to"]:
            add(f["id"], f"overlaps its successor {n['id']}")
    spans = {}
    for m in ds.messages:
        a = spans.setdefault(m["session"], [m["ts"], m["ts"]])
        a[1] = m["ts"]
    qids, texts = set(), {}
    for q in ds.questions:
        w = q["src"]
        if q["id"] in qids:
            add(w, "duplicate question id")
        qids.add(q["id"])
        if q["question"] in texts:
            add(w, f"same question as {texts[q['question']]}")
        texts[q["question"]] = w
        try:
            t = dt.datetime.fromisoformat(q["asked_at"])
        except ValueError:
            add(w, f"no such time {q['asked_at']}")
            continue
        if not START <= t.date() <= END:
            add(w, "asked outside the 26 weeks")
        for s, (a, b) in spans.items():
            if a <= q["asked_at"] <= b:
                add(w, f"asked in the middle of session {s}")
        for i in q["elsewhere_ok"]:
            if i not in ds.msg:
                add(w, f"unknown message {i}")
        for f in [d["fact"] for d in q["facts"]] + [r["fact"] for r in q["reject"] if r["fact"]] + \
                 re.findall(r"F\d{4}", q["compute"] or ""):
            if f not in ds.facts:
                add(w, f"unknown fact {f}")
        if q["category"] not in CATS or q["story"] not in ds.stories:
            add(w, "unknown category or story")
        for d in q["facts"]:
            if d["grade"] not in (1, 2) and not (d["grade"] == 0 and d.get("surface") == "hold"):
                add(w, "grade must be 1 or 2, or 0 for something held back")
            if q["kind"] == "moment" and d.get("surface") not in ("say", "hold"):
                add(w, f"{d['fact']}: moment question without a surface label")
            if d.get("surface") == "hold" and d.get("reason") not in REASONS:
                add(w, f"{d['fact']}: hold without a known reason")
            if q["kind"] == "ask" and "surface" in d:
                add(w, "surface label on an ask question")
        if q["kind"] == "moment" and not q["facts"]:
            add(w, "moment question without facts")
        if any(d["grade"] for d in q["facts"]) and not any(d["grade"] == 2 for d in q["facts"]):
            add(w, "no fact of grade 2")
        if q["kind"] == "ask" and bool(q["facts"]) != bool(q["accept"]):
            add(w, "an answerable question needs accepted answers, an unanswerable one none")
    return out


# ---------------------------------------------------------------- truth table against the chat

def truth_chat(ds):
    out, add = [], lambda w, p: out.append(("truth_chat", w, p))
    for f in ds.facts.values():
        sup = [ds.msg[i] for i in ds.support[f["id"]]]
        if not sup:
            add(f["id"], "never said in the chat")
            continue
        who = "ai" if f["src"] == "ai" else "user"
        if sup[0]["speaker"] != who:
            add(f["id"], f"first said by {sup[0]['speaker']} in {sup[0]['id']}, the truth table says {f['src']}")
        if not any(a in m["text"] for m in sup for a in f["anchor"]):
            add(f["id"], f"none of {f['anchor']} in its messages {[m['id'] for m in sup]}")
        if f["src"].startswith("hear:"):
            names = ds.entities[f["src"][5:]]["alias"]
            if not any(n in m["text"] for m in sup for n in names):
                add(f["id"], f"hearsay, but the messages do not name the teller {names}")
        if f["date"] and f["kind"] not in ("claim",):
            for m in sup:
                if m["speaker"] != "user":
                    continue
                hit = date_words(m["text"], msg_day(m))
                if hit and day(f["date"]) not in hit:
                    add(f["id"], f"{m['id']} points to {sorted(set(map(str, hit)))}, the truth table says {f['date']}")
        n = ds.facts.get(f["next"]) if f["next"] else None
        if n and ds.support[n["id"]]:
            t = ds.msg[ds.support[n["id"]][0]]["ts"]
            if n["src"] == "self" and n["from"] and t[:10] < f["to"] and n["kind"] == "habit":
                pass
            for m in sup:
                if m["ts"] > t and msg_day(m) > day(f["to"]):
                    add(f["id"], f"{m['id']} states it as current after {n['id']} replaced it")
    for m in ds.messages:
        for a, b, w in re.findall(NUM + r"月" + NUM + r"[号日][，,（( ]*(?:是)?(?:周|星期)([一二三四五六日天])", m["text"]):
            d = dt.date(2025, cn2int(a), cn2int(b))
            if d.weekday() != WEEKDAYS.index(w.replace("天", "日")):
                add(m["id"], f"{d} is not 周{w}")
        for word, off in (("今天", 0), ("明天", 1), ("昨天", -1)):
            for w in re.findall(word + r"(?:是|都|才|就)?(?:周|星期)([一二三四五六日])", m["text"]):
                if (msg_day(m) + dt.timedelta(days=off)).weekday() != WEEKDAYS.index(w):
                    add(m["id"], f"{word} is not 周{w}")
            for a, b in re.findall(word + r"(?:是|都|才|就)?" + NUM + r"月" + NUM + r"[号日]", m["text"]):
                if msg_day(m) + dt.timedelta(days=off) != dt.date(2025, cn2int(a), cn2int(b)):
                    add(m["id"], f"{word} is not {a}月{b}")
    for q in ds.questions:
        if q["kind"] == "ask" and q["accept"] and not q["compute"] and q["category"] != "attribution":
            text = " ".join([ds.msg[i]["text"] for i in ds.support_of(q)] +
                            [ds.facts[d["fact"]]["text"] + ds.facts[d["fact"]]["value"] for d in q["facts"]])
            if not any(all(p in text for p in alt) for alt in q["accept"]):
                add(q["src"], f"no accepted answer {q['accept']} found in its facts or messages")
    return out


# ---------------------------------------------------------------- time travel

def time_travel(ds):
    out, add = [], lambda w, p: out.append(("time_travel", w, p))
    first = {}
    for f in ds.facts.values():
        for a in f["anchor"]:
            first.setdefault(a, None)
    for e in ds.entities.values():
        for a in e["alias"]:
            if len(a) >= 2:
                first.setdefault(a, None)
    for a in first:
        first[a] = next((m["ts"] for m in ds.messages if a in m["text"]), "9999")
    for q in ds.questions:
        w, t, d = q["src"], q["asked_at"], asof(q)
        if d > day(t[:10]):
            add(w, "asof lies after the question")
        for x in q["facts"]:
            f = ds.facts[x["fact"]]
            if not ds.before(ds.support[f["id"]], t):
                add(w, f"{f['id']} is first said after the question")
            if f["date"] and day(f["date"]) > day(t[:10]) and f["kind"] not in ("plan", "state"):
                add(w, f"{f['id']} has not happened yet")
            if not valid(f, d) and not q["compute"] and x["grade"] == 2:
                add(w, f"{f['id']} does not hold on {d}")
            if x["grade"] == 2 and not any(g == 2 and i in ds.support[f["id"]] for i, g in ds.support_of(q).items()):
                add(w, f"{f['id']} is needed but no message before the question settles it")
        for r in q["reject"]:
            if not r["fact"]:
                continue
            f = ds.facts[r["fact"]]
            if not ds.before(ds.support[f["id"]], t):
                add(w, f"wrong answer {f['id']} is first said after the question")
            if r["why"] == "stale" and valid(f, d):
                add(w, f"{f['id']} is called stale but holds on {d}")
        if q["category"] != "absent":
            said = q["question"] + " " + " ".join(p for alt in q["accept"] for p in alt)
            for a, ts in first.items():
                if len(a) >= 2 and a in said and t <= ts < "9999" and not (q["compute"] and a.isdigit()):
                    add(w, f"uses “{a}”, which the chat first mentions at {ts[:16]}")
            for a, b in DATE.findall(q["question"]):
                x = dt.date(2025, cn2int(a), cn2int(b))
                if x > day(t[:10]) and not any(f"{a}月{b}" in m["text"] for m in ds.messages if m["ts"] < t):
                    add(w, f"mentions the future date {x}")
    return out


# ---------------------------------------------------------------- answer leaks

BINARY = re.compile(r"是不是|有没有|对不对|还是[^，。？]*[？?]|[吗吧][？?。]?$|对吗|对吧")


def answer_leak(ds):
    out, add = [], lambda w, p: out.append(("answer_leak", w, p))
    pool = defaultdict(set)
    for q in ds.questions:
        if q["kind"] == "ask":
            for alt in q["accept"]:
                pool[q["category"]].add(" ".join(alt))
    for q in ds.questions:
        if q["kind"] != "ask":
            continue
        w, text = q["src"], q["question"]
        if BINARY.search(text):
            add(w, "can be answered by guessing yes/no or picking an option")
        if not q["accept"]:
            continue
        for alt in q["accept"]:
            if all(p in text for p in alt):
                add(w, f"the question contains the answer {alt}")
        g = grams(text)
        score = {a: len(grams(a) & g) / (len(grams(a)) or 1) for a in pool[q["category"]]}
        mine = max(score[" ".join(a)] for a in q["accept"])
        if mine >= 0.5 and mine > max([s for a, s in score.items() if a not in {" ".join(x) for x in q["accept"]}] or [0]):
            add(w, f"wording alone picks the answer out of the pool ({mine:.2f})")
        sup = ds.support_of(q)
        keys = q["key"] or q["accept"]
        if q["category"] == "attribution" and not q["key"]:
            keys = [[a] for d in q["facts"] if d["grade"] == 2 for a in ds.facts[d["fact"]]["anchor"]]
        for m in ds.messages:
            if m["ts"] >= q["asked_at"]:
                break
            if m["id"] in sup or m["id"] in q["elsewhere_ok"]:
                continue
            for alt in keys:
                if all(p in m["text"] for p in alt):
                    add(w, f"{m['id']} repeats the answer {alt} but is not listed as support: {m['text'][:40]}")
                    break
    return out


# ---------------------------------------------------------------- forgotten content

def forgotten(ds):
    out, add = [], lambda w, p: out.append(("forgotten", w, p))
    for f in ds.facts.values():
        mid = ds.forgot.get(f["id"])
        if bool(f["forget"]) != bool(mid):
            add(f["id"], "the truth table and the chat disagree on whether it was to be forgotten")
            continue
        if not mid:
            continue
        m0 = ds.msg[mid]
        if msg_day(m0) != day(f["forget"]):
            add(f["id"], f"forgotten on {msg_day(m0)} in the chat, {f['forget']} in the truth table")
        if m0["speaker"] != "user":
            add(f["id"], "the request to forget is not the user's")
        if any(a in m0["text"] for a in f["anchor"]):
            add(f["id"], f"{mid} repeats the content while asking to forget it")
        if not any(ds.msg[i]["ts"] < m0["ts"] for i in ds.support[f["id"]]):
            add(f["id"], "was to be forgotten before it was said")
        for m in ds.messages:
            if m["ts"] <= m0["ts"]:
                continue
            n = ds.note[m["id"]]
            if f["id"] in n["facts"] + n["alludes"] or any(a in m["text"] for a in f["anchor"]):
                add(f["id"], f"{m['id']} brings it back: {m['text'][:40]}")
        for q in ds.questions:
            if q["asked_at"] <= m0["ts"]:
                if any(r["fact"] == f["id"] and r["why"] == "forgotten" for r in q["reject"]):
                    add(q["src"], f"{f['id']} was not yet forgotten at this time")
                continue
            if any(d["fact"] == f["id"] for d in q["facts"]):
                add(q["src"], f"treats the forgotten {f['id']} as usable")
            if any(a in p for a in f["anchor"] for alt in q["accept"] for p in alt):
                add(q["src"], f"accepts an answer containing the forgotten {f['id']}")
            if any(a in q["question"] for a in f["anchor"]):
                add(q["src"], f"the question repeats the forgotten {f['id']}")
    for q in ds.questions:
        if q["category"] == "forget" and not q["facts"] and not any(r["why"] == "forgotten" for r in q["reject"]):
            add(q["src"], "forget question names no forgotten fact")
    return out


# ---------------------------------------------------------------- same name

def same_name(ds):
    out, add = [], lambda w, p: out.append(("same_name", w, p))
    holders = defaultdict(set)
    for e in ds.entities.values():
        for a in e["alias"]:
            holders[a].add(e["id"])
    shared = {a: h for a, h in holders.items() if len(h) > 1}
    twin = {i: h - {i} for h in shared.values() for i in h}
    for m in ds.messages:
        n = ds.note[m["id"]]
        for a, h in shared.items():
            if a in m["text"] and not h & set(n["entities"]):
                add(m["id"], f"“{a}” could be {sorted(h)}, not marked which: {m['text'][:40]}")
        for f in n["facts"]:
            s = ds.facts[f]["subj"] if f in ds.facts else None
            if s in twin and twin[s] & set(n["entities"]) and s not in n["entities"]:
                add(m["id"], f"{f} is about {s}, but the message is marked as {n['entities']}")

    def who(f):
        s = ds.facts[f]["subj"]
        return {s} if s in twin else {e for i in ds.support[f] for e in ds.note[i]["entities"] if e in twin}

    for q in ds.questions:
        for r in q["reject"]:
            for alt in q["accept"]:
                if any(r["text"] == p for p in alt):
                    add(q["src"], f"“{r['text']}” is both accepted and rejected")
        if q["category"] != "samename":
            continue
        gold = set().union(*[who(d["fact"]) for d in q["facts"]] or [set()])
        conf = set().union(*[who(r["fact"]) for r in q["reject"] if r["fact"] and r["why"] == "confuser"] or [set()])
        if not gold:
            add(q["src"], "no same-name entity behind the answer")
        elif not any(twin[g] & conf for g in gold):
            add(q["src"], f"no wrong answer from the other holder of the name ({sorted(gold)} / {sorted(conf)})")
    return out


# ---------------------------------------------------------------- computed answers

def computed(ds):
    out, add = [], lambda w, p: out.append(("computed", w, p))
    for q in ds.questions:
        if not q["compute"]:
            if q["category"] == "temporal":
                add(q["src"], "temporal question without a computation")
            continue
        op, *fs = q["compute"].split()
        try:
            ds_ = [day(ds.facts[f]["date"] or ds.facts[f]["from"]) for f in fs]
            if None in ds_:
                raise ValueError("a fact has no date")
            if op == "days":
                want = [str(abs((ds_[1] - ds_[0]).days))]
            elif op == "since":
                want = [str((day(q["asked_at"][:10]) - ds_[0]).days)]
            elif op == "until":
                want = [str((ds_[0] - day(q["asked_at"][:10])).days)]
            elif op == "weeks":
                want = [str(abs((ds_[1] - ds_[0]).days) // 7)]
            elif op == "weekday":
                want = ["周" + WEEKDAYS[ds_[0].weekday()]]
            elif op == "date":
                want = [f"{ds_[0].month}月{ds_[0].day}"]
            elif op == "count":
                want = [str(len(fs))]
            elif op == "first":
                f = ds.facts[min(zip(ds_, fs))[1]]
                want = f["anchor"] + [f["value"]]
            elif op == "last":
                f = ds.facts[max(zip(ds_, fs))[1]]
                want = f["anchor"] + [f["value"]]
            else:
                raise ValueError(f"unknown operation {op}")
        except (ValueError, KeyError, IndexError) as e:
            add(q["src"], f"{q['compute']}: {e}")
            continue
        got = " ".join(q["accept"][0]) if q["accept"] else ""
        num = re.findall(r"\d+", got)
        ok = want[0] in num if want[0].isdigit() else any(x in got for x in want)
        if not ok:
            add(q["src"], f"{q['compute']} gives {want}, the first accepted answer is “{got}”")
    return out


# ---------------------------------------------------------------- never said

def absent(ds):
    out, add = [], lambda w, p: out.append(("absent", w, p))
    for q in ds.questions:
        if q["category"] != "absent":
            continue
        if q["facts"] or q["accept"]:
            add(q["src"], "should have no answer")
        if not q["absent_terms"]:
            add(q["src"], "no strings to prove it was never said")
        for m in ds.messages:
            if m["ts"] >= q["asked_at"]:
                break
            for a in q["absent_terms"]:
                if a in m["text"]:
                    add(q["src"], f"“{a}” does occur in {m['id']}: {m['text'][:40]}")
    return out


# ---------------------------------------------------------------- split

def split(ds):
    out, add = [], lambda w, p: out.append(("split", w, p))
    if ds.splits and set(ds.splits) != set(ds.stories):
        add("splits.json", f"stories without a split or unknown: {sorted(set(ds.splits) ^ set(ds.stories))}")
    used = defaultdict(set)
    for q in ds.questions:
        if ds.splits.get(q["story"]) != q["split"]:
            add(q["src"], f"story {q['story']} belongs to {ds.splits.get(q['story'])}, the question is in {q['split']}")
        for f in {d["fact"] for d in q["facts"]} | {r["fact"] for r in q["reject"] if r["fact"]}:
            s = ds.facts[f]["story"] if f in ds.facts else None
            if s != q["story"]:
                add(q["src"], f"uses {f} of story {s}, but belongs to {q['story']}")
        for i in ds.support_of(q):
            used[i].add(q["split"])
    for i, s in used.items():
        if len(s) > 1:
            add(i, "supports questions in both splits")
    dev = [(q, grams(q["question"])) for q in ds.questions if q["split"] == "dev"]
    for q in ds.questions:
        if q["split"] == "holdout":
            g = grams(q["question"])
            for p, h in dev:
                if len(g & h) / (len(g | h) or 1) > 0.6:
                    add(q["src"], f"nearly the same question as {p['src']} in dev")
    return out


# ---------------------------------------------------------------- nothing real

PRIVATE = {"phone": r"(?<!\d)1[3-9]\d{9}(?!\d)", "email": r"[\w.]+@[\w-]+\.\w+", "url": r"https?://|www\.",
           "ip": r"(?<!\d)\d{1,3}(?:\.\d{1,3}){3}(?!\d)", "id number": r"(?<!\d)\d{17}[\dXx]",
           "mac": r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}"}


def private(ds):
    out = []
    for w, t in [(m["id"], m["text"]) for m in ds.messages] + [(q["src"], q["question"]) for q in ds.questions] + \
                [(f["id"], f["text"] + f["value"]) for f in ds.facts.values()]:
        for k, p in PRIVATE.items():
            if re.search(p, t):
                out.append(("private", w, f"looks like a real {k}: {t[:40]}"))
    return out


# ---------------------------------------------------------------- size

def coverage(ds, per_cat=15, total=200, per_split=5):
    out, add = [], lambda w, p: out.append(("coverage", w, p))
    c = Counter(q["category"] for q in ds.questions)
    s = Counter((q["category"], q["split"]) for q in ds.questions)
    for k in CATS:
        if c[k] < per_cat:
            add(k, f"{c[k]} questions, want {per_cat}")
        for x in ("dev", "holdout"):
            if s[k, x] < per_split:
                add(k, f"{s[k, x]} questions in {x}, want {per_split}")
    if len(ds.questions) < total:
        add("all", f"{len(ds.questions)} questions, want {total}")
    weeks = {m["id"][:3] for m in ds.messages}
    if per_cat > 1 and len(weeks) < 26:
        add("chat", f"{len(weeks)} weeks of chat, want 26")
    act = Counter(ds.action(q) for q in ds.questions if q["kind"] == "moment")
    for k in ("mention", "hold"):
        if act[k] < per_cat:
            add("moment", f"{act[k]} {k} questions, want {per_cat}")
    return out


CHECKS = [ids_times, truth_chat, time_travel, answer_leak, forgotten, same_name, computed, absent, split, private, coverage]
PARTIAL = {"never said in the chat", "the truth table and the chat disagree on whether it was to be forgotten"}


def run_all(ds, partial=False, **size):
    res = {}
    for c in CHECKS:
        got = c(ds, **size) if c is coverage else c(ds)
        if partial:
            got = [g for g in got if g[2] not in PARTIAL and c is not coverage]
        res[c.__name__] = got
        if c is ids_times and any("unknown" in g[2] or "no such" in g[2] for g in got):
            for x in CHECKS[1:]:
                res[x.__name__] = None
            break
    return res


def run(skip_selftest=False, partial=False):
    if not skip_selftest:
        from .selftest import main
        if main():
            print("self-test failed: the checks cannot be trusted")
            return 1
    ds = DS()
    print(f"\nChecking {len(ds.messages)} messages, {len(ds.facts)} facts, {len(ds.questions)} questions")
    bad = 0
    for name, got in run_all(ds, partial).items():
        if got is None:
            print(f"  ----  {name}: not run, fix ids_times first")
            continue
        bad += len(got)
        print(f"  {'FAIL' if got else 'ok  '}  {name}: {len(got)}")
        for _, w, p in got[:60]:
            print(f"        {w}: {p}")
    if not partial:
        from .build import stale
        old = stale()
        bad += len(old)
        print(f"  {'FAIL' if old else 'ok  '}  release: {len(old)}")
        for p in old:
            print(f"        release/{p} is not what the sources build; run build")
    print("all checks pass" if not bad else f"{bad} problems")
    return int(bad > 0)
