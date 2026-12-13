"""Offline baselines. They see only the messages sent before the question, never the labels."""
import math
import re
from collections import Counter


def tokens(s):
    """character bigrams for Chinese, whole words for Latin letters and digits"""
    s = s.lower()
    out = re.findall(r"[a-z0-9.]+", s)
    for run in re.findall(r"[一-鿿]+", s):
        out += [run[i:i + 2] for i in range(len(run) - 1)] or [run]
    return out


class BM25:
    def __init__(self, messages, k1=1.2, b=0.75):
        self.m, self.k1, self.b = messages, k1, b
        self.tf = [Counter(tokens(m["text"])) for m in messages]
        self.len = [sum(t.values()) for t in self.tf]

    def scores(self, query, ts):
        n = sum(m["ts"] < ts for m in self.m)
        if not n:
            return []
        avg = sum(self.len[:n]) / n or 1
        q = set(tokens(query))
        df = Counter(t for d in self.tf[:n] for t in d if t in q)
        out = []
        for i in range(n):
            s = 0.0
            for t in q & self.tf[i].keys():
                f = self.tf[i][t]
                s += math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) * f * (self.k1 + 1) / \
                    (f + self.k1 * (1 - self.b + self.b * self.len[i] / avg))
            out.append(s)
        return out


def bm25(ix, q):
    return ix.scores(q["question"], q["asked_at"])


def bm25_context(ix, q):
    """a message also gets part of the score of its neighbours in the same session"""
    s = bm25(ix, q)
    out = []
    for i in range(len(s)):
        near = [0.5 ** abs(d) * s[i + d] for d in (-2, -1, 1, 2)
                if 0 <= i + d < len(s) and ix.m[i + d]["session"] == ix.m[i]["session"]]
        out.append(s[i] + 0.5 * sum(near))
    return out


def recent(ix, q):
    n = sum(m["ts"] < q["asked_at"] for m in ix.m)
    return [1 + i / n for i in range(n)]


SYSTEMS = {"bm25": bm25, "bm25_context": bm25_context, "recent": recent}


def rank(scores, messages, k=50):
    """best first; ties go to the newer message; zero scores are not results"""
    order = sorted((i for i, s in enumerate(scores) if s > 0), key=lambda i: (-scores[i], -i))[:k]
    return [(messages[i]["id"], scores[i]) for i in order]


def predict(system, ix, questions, abstain_below=0.0, speak_from=0.0):
    out = []
    for q in questions:
        r = rank(SYSTEMS[system](ix, q), ix.m)
        top = r[0][1] if r else 0.0
        out.append(dict(id=q["id"], ranked=[i for i, _ in r], abstain=top < abstain_below or not r, top=top,
                        surface=[i for i, _ in r[:3]] if r and top >= speak_from else []))
    return out

