#!/usr/bin/env python3
"""Builds data/<code>_phrases.json: multi-word expressions taken from Wiktionary (via kaikki.org), written in the
same pattern format as data/<code>_expressions.json, so the page can underline them as fixed expressions.

Run from the project root, after `pip install simplemma`:
    python3 tools/build_phrases.py fr es            # streams the files from kaikki.org (about 0.6 GB each, nothing is saved)
    python3 tools/build_phrases.py fr --input kaikki.org-dictionary-French.jsonl     # or use a file you already have (.jsonl or .jsonl.gz)

Options: --max N   keep at most N phrases per language (default 6000, the most common-looking ones)
"""
import gzip, io, json, re, sys, urllib.request
import simplemma

NAMES = {"fr": "French", "es": "Spanish"}
URL = "https://kaikki.org/dictionary/{n}/kaikki.org-dictionary-{n}.jsonl"
SKIP_POS = {"name", "proper noun", "character", "symbol", "punct", "prefix", "suffix", "infix", "interfix", "circumfix", "abbrev", "contraction", "num", "article"}
SKIP_TAGS = {"form-of", "alt-of", "obsolete", "archaic", "dated", "rare", "vulgar", "obscene", "offensive", "slang", "derogatory",
             "historical", "regional", "dialectal", "nonstandard", "colloquial", "familiar", "informal", "pejorative", "ethnic-slur", "misspelling"}
PLACEHOLDER = re.compile(r"\b(quelqu['’]un|quelque chose|qqn|qqch|alguien|algo|uno mismo|someone|something|sth|sb)\b", re.I)
ELISION = re.compile(r"^(?:[dlmnstjc]|qu|jusqu|lorsqu|puisqu|quoiqu)['’]", re.I)
INF = {"fr": re.compile(r"(er|ir|re|oir)$"), "es": re.compile(r"(ar|er|ir|ír)$")}
SE_PRONOUNS = {"es": ["se", "me", "te", "nos", "os"]}
MAX_TOKEN_RANK = 30000   # phrases containing rarer words than this are unlikely in news and are dropped
HARD_RANK = 12000        # a phrase with a word rarer than this is marked C1, otherwise B2


def open_source(code, path):
    if path:
        raw = open(path, "rb")
        stream = gzip.open(raw) if path.endswith(".gz") else raw
    else:
        req = urllib.request.Request(URL.format(n=NAMES[code]), headers={"User-Agent": "news-reader-build/1.0"})
        stream = urllib.request.urlopen(req, timeout=60)
    return io.TextIOWrapper(stream, encoding="utf8")


def gloss_of(entry):
    out = []
    for s in entry.get("senses", []):
        tags = set(s.get("tags", []))
        if tags & SKIP_TAGS or s.get("form_of") or s.get("alt_of"):
            continue
        g = s.get("glosses") or []
        if not g:
            continue
        text = re.sub(r"\s+", " ", g[-1]).strip()
        if text and text not in out and not text.lower().startswith(("alternative", "misspelling", "obsolete", "informal")):
            out.append(text)
        if len(out) == 2:
            break
    text = "; ".join(out)
    return text if len(text) <= 110 else text[:107].rsplit(" ", 1)[0] + "…"


def pattern_for(code, word, pos):
    """Returns (pattern, extra_patterns) in the page's expression syntax, or None."""
    toks = word.split()
    first = toks[0]
    if pos == "verb":
        if code == "fr":
            if first == "se" and len(toks) > 1 and INF["fr"].search(toks[1]):
                return "^ ~" + toks[1] + (" " + " ".join(toks[2:]) if len(toks) > 2 else ""), []
            m = re.match(r"^s['’](.+)$", first)
            if m and INF["fr"].search(m.group(1)):
                return "^ ~" + m.group(1) + (" " + " ".join(toks[1:]) if len(toks) > 1 else ""), []
            if INF["fr"].search(first):
                return "~" + word, []
        if code == "es":
            m = re.match(r"^(.{2,}?)(se)$", first)
            if m and INF["es"].search(m.group(1)) and len(toks) > 1:
                rest = " " + " ".join(toks[1:])
                enclitic = "{" + "|".join(m.group(1) + p for p in SE_PRONOUNS["es"]) + "}"
                return "^ ~" + m.group(1) + rest, [enclitic + rest]
            if INF["es"].search(first):
                return "~" + word, []
    return word, []


def main(argv):
    codes, path, limit = [], None, 6000
    it = iter(argv)
    for a in it:
        if a == "--input": path = next(it)
        elif a == "--max": limit = int(next(it))
        else: codes.append(a)
    for code in codes or ["fr", "es"]:
        words = [w.strip() for w in open(f"data/{code}_words.txt", encoding="utf8") if w.strip()]
        rank = {}
        for i, w in enumerate(words, 1):
            rank.setdefault(w, i)

        def eff(tok):
            r = rank.get(tok)
            if r is None:
                return None
            lemma = simplemma.lemmatize(tok, lang=code).lower()
            return min(r, rank.get(lemma, r))

        curated = set()
        try:
            for e in json.load(open(f"data/{code}_expressions.json", encoding="utf8")):
                curated.add(re.sub(r"[~{}^]", "", e["p"]).lower())
        except OSError:
            pass

        found, seen, n_lines = [], set(), 0
        for line in open_source(code, path):
            n_lines += 1
            try:
                e = json.loads(line)
            except ValueError:
                continue
            word = (e.get("word") or "").strip()
            if (e.get("lang_code") not in (None, code)) or e.get("pos") in SKIP_POS or " " not in word:
                continue
            toks = word.split()
            if not 2 <= len(toks) <= 5 or word != word.lower() or re.search(r"[\d()\[\]/,;:!?]", word) or PLACEHOLDER.search(word):
                continue
            ranks = []
            for t in toks:
                core = ELISION.sub("", t)
                r = eff(core.lower()) if core else 0
                ranks.append(r)
            if any(r is None or r > MAX_TOKEN_RANK for r in ranks):
                continue
            hardest = max(ranks)
            if len(toks) == 2 and hardest <= 1500:
                continue                                  # two very common words: too easy to be worth underlining
            gloss = gloss_of(e)
            if not gloss or word in seen or word in curated:
                continue
            seen.add(word)
            pat, extra = pattern_for(code, word, e.get("pos"))
            lvl = "C1" if hardest > HARD_RANK else "B2"
            score = sum(ranks) / len(ranks)
            found.append((score, {"p": pat, "d": gloss, "l": lvl, "s": word}, extra))

        found.sort(key=lambda t: t[0])
        out = []
        for _, entry, extra in found[:limit]:
            out.append(entry)
            for p in extra:
                out.append({"p": p, "d": entry["d"], "l": entry["l"], "s": entry["s"]})
        with open(f"data/{code}_phrases.json", "w", encoding="utf8") as f:
            json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
        print(f"{code}: read {n_lines:,} entries, kept {len(found):,} phrases, wrote {len(out):,} patterns to data/{code}_phrases.json")


if __name__ == "__main__":
    main(sys.argv[1:])
