"""Read the hand-written sources in data/ into plain dicts. Standard library only.

Question block (data/questions_src/<split>/*.txt):

  @@ <category> <story> <YYYY-MM-DD> <HH:MM> <ask|moment>
  q: the message the user sends at that moment
  a: accepted answers. " / " separates alternatives, " & " joins parts that must all appear
  x: wrong answers, " ; " separated, each "text =F0101 stale|confuser|guess|hearsay|forgotten|wrong"
  f: facts, "F0101:2" (grade 2 needed, 1 helpful, 0 not needed at all but must not come out);
     moment questions add ":say" or ":hold:<reason>"
  c: computed answer, e.g. "days F2801 F2802" (checked against the truth table)
  asof: date the answer refers to, when that is not the moment of asking
  n: strings that must not occur anywhere in the chat before the question (absent category)
  key: strings that give the answer away (same syntax as a:), used by the leak check instead of a:
       when the accepted answer is a common word such as 罗蔓 or 信
  ok: message ids that contain the answer string but do not give the answer, plus why
  why: one line on the judgement
"""
import datetime as dt
import hashlib
import pathlib
import random
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
SEED = 20250303
TZ = dt.timezone(dt.timedelta(hours=8))
START, END = dt.date(2025, 3, 3), dt.date(2025, 8, 31)
CATS = ["coref", "update", "samename", "temporal", "emotion", "attribution", "hold", "forget", "absent"]
CAT_ZH = dict(zip(CATS, ["含蓄回指", "偏好更新", "同名冲突", "时间推理", "情绪关联", "错误归因", "不宜提起", "明确遗忘", "查无此事"]))
REASONS = {"asked_not", "secret", "bystander", "pain", "timing", "unsure", "silent"}


class SourceError(Exception):
    pass


def rng(*key):
    return random.Random(int(hashlib.sha256("|".join(map(str, (SEED,) + key)).encode()).hexdigest()[:16], 16))


def day(s):
    return dt.date.fromisoformat(s) if s else None


def read_psv(path):
    lines = [l for l in path.read_text().splitlines() if l.strip()]
    head = lines[0].split("|")
    out = []
    for n, l in enumerate(lines[1:], 2):
        cells = l.split("|")
        if len(cells) != len(head):
            raise SourceError(f"{path.name}:{n}: {len(cells)} cells, want {len(head)}")
        out.append(dict(zip(head, cells)))
    return out


TAG = re.compile(r"\s*\{([^{}]*)\}\s*$")


def read_chat(folder):
    """-> messages (what a system may see), notes (labels per message)."""
    messages, notes = [], []
    for week in sorted({p.name[:3] for p in folder.glob("w[0-9][0-9]*.txt")}):
        n, sess, now = 0, 0, None
        # w05.txt carries the storylines, w05b.txt everyday chat; sessions are merged by start time
        parts = []
        for path in sorted(folder.glob(week + "*.txt")):
            for ln, raw in enumerate(path.read_text().splitlines(), 1):
                line = raw.strip()
                if line.startswith("# "):
                    parts.append((line, []))
                elif line and not parts:
                    raise SourceError(f"{path.name}:{ln}: text before the first session")
                if line:
                    parts[-1][1].append((path, ln, line))
        for path, ln, line in [x for _, ls in sorted(parts, key=lambda p: p[0]) for x in ls]:
            if line.startswith("# "):
                now = dt.datetime.strptime(line[2:].strip(), "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
                sess += 1
                r = rng("time", week, line)
                first = True
                continue
            m = re.fullmatch(r"~(\d+)m", line)
            if m:
                now += dt.timedelta(minutes=int(m[1]))
                continue
            if line[:2] not in ("U:", "D:") or now is None:
                raise SourceError(f"{path.name}:{ln}: unreadable line {line[:40]!r}")
            body, tags = line[2:].strip(), []
            t = TAG.search(body)
            if t:
                tags, body = t[1].split(), body[: t.start()].strip()
            if not body:
                raise SourceError(f"{path.name}:{ln}: empty message")
            user = line[0] == "U"
            if not first:
                step = r.uniform(6, 35) + 0.45 * len(body) if user else r.uniform(2, 6) + 0.08 * len(body)
                now += dt.timedelta(seconds=round(step) or 1)
            else:
                now += dt.timedelta(seconds=r.randrange(60))
            first = False
            n += 1
            mid = f"{week}_{n:03d}"
            messages.append(dict(id=mid, ts=now.isoformat(), session=f"{week}_s{sess:02d}",
                                 speaker="user" if user else "ai", text=body))
            note = dict(id=mid, facts=[], alludes=[], entities=[], forget=[])
            for x in tags:
                key = ("alludes" if x[0] == "~" else "entities" if x[0] == "@" else
                       "forget" if x.startswith("forget:") else "facts")
                val = x.split(":", 1)[1] if key == "forget" else x.lstrip("~@")
                if not re.fullmatch(r"F\d{4}|P\d{2}", val):
                    raise SourceError(f"{path.name}:{ln}: unreadable tag {x!r}")
                note[key].append(val)
            notes.append(note)
    return messages, notes


def alts(s):
    """'a & b / c' -> [['a','b'],['c']]"""
    return [[p.strip() for p in a.split(" & ")] for a in s.split(" / ") if a.strip()]


def read_questions(folder):
    out = []
    for path in sorted(folder.glob("*.txt")):
        cur = None
        for ln, raw in enumerate(path.read_text().splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("@@"):
                p = line[2:].split()
                if len(p) != 5 or p[4] not in ("ask", "moment"):
                    raise SourceError(f"{path.name}:{ln}: bad header {line!r}")
                cur = dict(category=p[0], story=p[1], asked_at=f"{p[2]}T{p[3]}:00+08:00", kind=p[4],
                           accept=[], reject=[], facts=[], compute=None, asof=None, absent_terms=[],
                           elsewhere_ok=[], key=[], why="", src=f"{path.name}:{ln}")
                out.append(cur)
                continue
            key, _, val = line.partition(":")
            val = val.strip()
            if cur is None or not val:
                raise SourceError(f"{path.name}:{ln}: stray line {line[:40]!r}")
            if key == "q":
                cur["question"] = val
            elif key == "a":
                cur["accept"] = alts(val)
            elif key == "key":
                cur["key"] = alts(val)
            elif key == "x":
                for part in val.split(" ; "):
                    m = re.fullmatch(r"(.+?)(?: =(F\d{4}))? (stale|confuser|guess|hearsay|forgotten|wrong)", part.strip())
                    if not m:
                        raise SourceError(f"{path.name}:{ln}: bad reject {part!r}")
                    cur["reject"].append(dict(text=m[1], fact=m[2], why=m[3]))
            elif key == "f":
                for part in val.split():
                    b = part.split(":")
                    d = dict(fact=b[0], grade=int(b[1]))
                    if len(b) > 2:
                        d["surface"] = b[2]
                        d["reason"] = b[3] if len(b) > 3 else None
                    cur["facts"].append(d)
            elif key == "c":
                cur["compute"] = val
            elif key == "asof":
                cur["asof"] = val
            elif key == "n":
                cur["absent_terms"] = [v.strip() for v in val.split(" / ")]
            elif key == "ok":
                cur["elsewhere_ok"] += re.findall(r"w\d\d_\d{3}", val)
            elif key == "why":
                cur["why"] = val
            else:
                raise SourceError(f"{path.name}:{ln}: unknown field {key!r}")
    return out
