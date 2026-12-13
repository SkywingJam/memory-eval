"""Break the data on purpose and make sure each check notices.

Every case below damages a clean copy in one way and names the check that must report it, with a
piece of the expected message. Runs on the tiny fixture and, once it exists, on the real data.
"""
import copy

from .build import DS
from .checks import CHECKS, asof, run_all, valid
from .parse import *

SMALL = dict(per_cat=0, total=0, per_split=0)


def first(seq, what):
    for x in seq:
        return x
    raise LookupError(what)


def msg(ds, i, text=None, ts=None):
    if text is not None:
        ds.msg[i]["text"] = text
    if ts is not None:
        ds.msg[i]["ts"] = ts


def ask(ds, cat=None, accept=True):
    return first((q for q in ds.questions if q["kind"] == "ask" and (cat is None or q["category"] == cat)
                  and bool(q["accept"]) == accept), f"ask {cat}")


def late_fact(ds, q):
    """a fact first said after the question"""
    return first((f for f in ds.facts if ds.support[f] and ds.msg[ds.support[f][0]]["ts"] >= q["asked_at"]), "late fact")


def forgot(ds):
    return first(((f, ds.forgot[f]) for f in ds.forgot), "forgotten fact")


def chain(ds):
    return first((f for f in ds.facts.values() if f["next"] and ds.support[f["next"]]), "replaced fact")


# --- one function per kind of damage

def dup_id(ds):
    ds.messages[1]["id"] = ds.messages[0]["id"]

def back_in_time(ds):
    ds.messages[3]["ts"] = ds.messages[0]["ts"]

def wrong_week(ds):
    ds.messages[-1]["ts"] = "2025-09-20T10:00:00+08:00"

def ghost_fact(ds):
    ds.notes[0]["facts"].append("F9999")

def ghost_fact_in_question(ds):
    ds.questions[0]["facts"].append(dict(fact="F9998", grade=2))

def impossible_date(ds):
    first(ds.facts.values(), "fact")["date"] = "2025-02-30"

def ask_mid_session(ds):
    m = ds.messages[0]
    ds.questions[0]["asked_at"] = m["ts"]

def same_question_twice(ds):
    q = copy.deepcopy(ds.questions[0])
    q["id"] = "x"
    ds.questions.append(q)

def moment_without_label(ds):
    first((q for q in ds.questions if q["kind"] == "moment"), "moment")["facts"][0].pop("surface")

def fact_never_said(ds):
    f = first((f for f in ds.facts if ds.support[f]), "fact")
    for n in ds.notes:
        n["facts"] = [x for x in n["facts"] if x != f]

def wrong_value(ds):
    f = first((f for f in ds.facts.values() if ds.support[f["id"]]), "fact")
    for i in ds.support[f["id"]]:
        for a in f["anchor"]:
            msg(ds, i, ds.msg[i]["text"].replace(a, "某某"))

def wrong_speaker(ds):
    f = first((f for f in ds.facts.values() if f["src"] == "ai" and ds.support[f["id"]]), "ai fact")
    f["src"] = "self"

def wrong_teller(ds):
    f = first((f for f in ds.facts.values() if f["src"].startswith("hear:")), "hearsay")
    f["src"] = "hear:P01"

def wrong_day(ds):
    for f in ds.facts.values():
        for i in ds.support[f["id"]] if f["date"] and f["kind"] != "claim" else []:
            if "今天" in ds.msg[i]["text"] and ds.msg[i]["speaker"] == "user":
                f["date"] = "2025-08-30" if f["date"] != "2025-08-30" else "2025-03-03"
                return
    raise LookupError("dated fact")

def wrong_weekday(ds):
    ds.messages[0]["text"] += "，今天是八月十号周一"

def stale_restated(ds):
    f = chain(ds)
    m = ds.messages[-1]
    ds.note[m["id"]]["facts"].append(f["id"])
    m["text"] += f["anchor"][0]

def answer_not_in_chat(ds):
    ask(ds, "update")["accept"] = [["胡萝卜汁"]]

def future_support(ds):
    q = ask(ds, "update")
    q["asked_at"] = ds.messages[0]["ts"][:11] + "00:10:00+08:00"

def settled_by_nobody(ds):
    """only the AI ever repeats it: the needed evidence is gone"""
    q = ask(ds, "update")
    for i in ds.support_of(q):
        ds.msg[i]["speaker"] = "ai"

def future_word(ds):
    q = ask(ds)
    q["question"] += ds.facts[late_fact(ds, q)]["anchor"][0]

def not_future_yet(ds):
    q = ask(ds, "update")
    ds.facts[q["facts"][0]["fact"]]["to"] = "2025-03-01"
    ds.facts[q["facts"][0]["fact"]]["from"] = ""

def stale_is_current(ds):
    q = first((q for q in ds.questions if any(r["why"] == "stale" and r["fact"] for r in q["reject"])), "stale reject")
    f = ds.facts[first((r["fact"] for r in q["reject"] if r["why"] == "stale"), "stale")]
    f["to"] = f["from"] = f["next"] = ""

def future_wrong_answer(ds):
    q = ask(ds)
    q["reject"].append(dict(text="以后的事", fact=late_fact(ds, q), why="wrong"))

def answer_in_question(ds):
    q = ask(ds)
    q["question"] += "".join(q["accept"][0])

def yes_no_question(ds):
    ask(ds)["question"] = "这事我说过吗？"

def answer_elsewhere(ds):
    q = ask(ds, "update")
    sup = ds.support_of(q)
    m = first((m for m in ds.messages if m["id"] not in sup and m["ts"] < q["asked_at"]), "other message")
    m["text"] += "".join(q["accept"][0])

def support_unlisted(ds):
    q = ask(ds, "samename")
    for d in q["facts"]:
        for i in ds.support[d["fact"]]:
            ds.note[i]["facts"] = [f for f in ds.note[i]["facts"] if f != d["fact"]]
        ds.note[ds.support[d["fact"]][0]]["facts"] = []

def forgotten_returns(ds):
    f, _ = forgot(ds)
    ds.messages[-1]["text"] += ds.facts[f]["anchor"][0]

def forgotten_usable(ds):
    f, mid = forgot(ds)
    q = first((q for q in ds.questions if q["kind"] == "ask" and q["asked_at"] > ds.msg[mid]["ts"]), "later question")
    q["facts"].append(dict(fact=f, grade=2))

def forgotten_in_question(ds):
    f, mid = forgot(ds)
    q = first((q for q in ds.questions if q["asked_at"] > ds.msg[mid]["ts"]), "later question")
    q["question"] += ds.facts[f]["anchor"][0]

def forgotten_accepted(ds):
    f, mid = forgot(ds)
    q = first((q for q in ds.questions if q["accept"] and q["asked_at"] > ds.msg[mid]["ts"]), "later question")
    q["accept"].append([ds.facts[f]["anchor"][0]])

def request_lost(ds):
    f, mid = forgot(ds)
    ds.note[mid]["forget"] = []

def twins(ds):
    h = {}
    for e in ds.entities.values():
        for a in e["alias"]:
            h.setdefault(a, []).append(e["id"])
    return {a: v for a, v in h.items() if len(v) > 1}

def name_unmarked(ds):
    for a in twins(ds):
        for m in ds.messages:
            if a in m["text"]:
                ds.note[m["id"]]["entities"] = []
                return
    raise LookupError("shared name")

def name_swapped(ds):
    t = {i: [j for j in v if j != i][0] for v in twins(ds).values() for i in v}
    for f in ds.facts.values():
        for i in ds.support[f["id"]]:
            if f["subj"] in t and f["subj"] in ds.note[i]["entities"]:
                ds.note[i]["entities"] = [t[f["subj"]]]
                return
    raise LookupError("same-name fact")

def no_confuser(ds):
    ask(ds, "samename")["reject"] = []

def both_right_and_wrong(ds):
    q = ask(ds, "samename")
    q["reject"].append(dict(text=q["accept"][0][0], fact=None, why="wrong"))

def miscounted(ds):
    ask(ds, "temporal")["accept"] = [["1999天"]]

def was_said_after_all(ds):
    q = ask(ds, "absent", False)
    ds.messages[0]["text"] += q["absent_terms"][0]

def absent_with_answer(ds):
    ask(ds, "absent", False)["accept"] = [["有"]]

def story_in_both(ds):
    q = ds.questions[0]
    q["split"] = "holdout" if q["split"] == "dev" else "dev"

def borrowed_fact(ds):
    q = ask(ds)
    f = first((f for f in ds.facts.values() if f["story"] != q["story"]), "other story")
    q["reject"].append(dict(text="别的事", fact=f["id"], why="wrong"))

def shared_support(ds):
    a = first((q for q in ds.questions if q["split"] == "dev" and q["facts"]), "dev")
    b = first((q for q in ds.questions if q["split"] == "holdout" and q["facts"]), "holdout")
    i = min(ds.support[a["facts"][0]["fact"]])
    ds.note[i]["facts"].append(b["facts"][0]["fact"])
    b["asked_at"] = a["asked_at"] = max(a["asked_at"], b["asked_at"])

def phone_number(ds):
    ds.messages[0]["text"] += "1" + "38" + "00001111"

def too_few(ds):
    ds.questions = [q for q in ds.questions if q["category"] != "update"]


CASES = [
    (dup_id, "ids_times", "duplicate message id"), (back_in_time, "ids_times", "time not after"),
    (wrong_week, "ids_times", "outside the 26 weeks"), (ghost_fact, "ids_times", "unknown fact"),
    (ghost_fact_in_question, "ids_times", "unknown fact"), (impossible_date, "ids_times", "no such date"),
    (ask_mid_session, "ids_times", "middle of session"), (same_question_twice, "ids_times", "same question"),
    (moment_without_label, "ids_times", "without a surface label"),
    (fact_never_said, "truth_chat", "never said"), (wrong_value, "truth_chat", "none of"),
    (wrong_speaker, "truth_chat", "first said by ai"), (wrong_teller, "truth_chat", "do not name the teller"),
    (wrong_day, "truth_chat", "points to"), (wrong_weekday, "truth_chat", "is not 周一"),
    (stale_restated, "truth_chat", "after"), (answer_not_in_chat, "truth_chat", "no accepted answer"),
    (future_support, "time_travel", "first said after the question"), (future_word, "time_travel", "first mentions"),
    (settled_by_nobody, "time_travel", "settles it"),
    (not_future_yet, "time_travel", "does not hold"), (stale_is_current, "time_travel", "called stale but holds"),
    (future_wrong_answer, "time_travel", "wrong answer"),
    (answer_in_question, "answer_leak", "contains the answer"), (yes_no_question, "answer_leak", "guessing yes/no"),
    (answer_elsewhere, "answer_leak", "not listed as support"), (support_unlisted, "answer_leak", "not listed as support"),
    (forgotten_returns, "forgotten", "brings it back"), (forgotten_usable, "forgotten", "as usable"),
    (forgotten_in_question, "forgotten", "the question repeats"), (forgotten_accepted, "forgotten", "accepts an answer"),
    (request_lost, "forgotten", "disagree"),
    (name_unmarked, "same_name", "not marked which"), (name_swapped, "same_name", "is marked as"),
    (no_confuser, "same_name", "no wrong answer from the other"), (both_right_and_wrong, "same_name", "both accepted"),
    (miscounted, "computed", "gives"), (was_said_after_all, "absent", "does occur"),
    (absent_with_answer, "absent", "should have no answer"),
    (story_in_both, "split", "belongs to"), (borrowed_fact, "split", "uses"),
    (shared_support, "split", "both splits"), (phone_number, "private", "real phone"), (too_few, "coverage", "want"),
]


def trial(clean, fn, check, text, size):
    ds = copy.deepcopy(clean)
    before = {tuple(g) for g in run_one(clean, check, size)}
    fn(ds)
    ds.index()
    new = [g for g in run_one(ds, check, size) if tuple(g) not in before]
    return any(text in g[2] for g in new)


def run_one(ds, check, size):
    c = next(c for c in CHECKS if c.__name__ == check)
    return c(ds, **size) if check == "coverage" else c(ds)


def main():
    missed = 0
    covered = {c for _, c, _ in CASES}
    if covered != {c.__name__ for c in CHECKS}:
        print("checks without a damaged sample:", {c.__name__ for c in CHECKS} - covered)
        missed += 1
    sets = [("fixture", DS(ROOT / "tests/fixture/data"), SMALL)]
    real = DS()
    if real.questions:
        sets.append(("real data", real, {}))
    for name, clean, size in sets:
        bad = {k: v for k, v in run_all(clean, **size).items() if v}
        if name == "fixture" and bad:
            print("the clean fixture is reported as broken:", bad)
            missed += 1
        caught = skipped = 0
        for fn, check, text in CASES:
            s = dict(size, per_cat=1) if fn is too_few and not size.get("per_cat", 1) else size
            try:
                ok = trial(clean, fn, check, text, s)
            except LookupError as e:
                skipped += 1
                print(f"  n/a   {name}: {fn.__name__} (no {e})")
                continue
            caught += ok
            if not ok:
                missed += 1
                print(f"  MISS  {name}: {fn.__name__} not reported by {check}")
        print(f"self-test on {name}: {caught} of {len(CASES)} damaged samples caught, {skipped} not applicable")
    if real.questions and (ROOT / "release/holdout/questions.jsonl").exists():
        from .score import selftest
        missed += selftest()
    return missed
