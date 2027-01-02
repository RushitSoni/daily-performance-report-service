"""Where each title's label comes from, in this order:
a person's correction, a code rule, a saved title, a near match, then the model."""
import hashlib, json, logging, math, re, sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
import httpx
from app import config
from app.llm import worksplit as w

BROWSERS = re.compile(r"\s*[-\u2013\u2014]\s*(google chrome|mozilla firefox|microsoft\W*edge|brave)\s*$")
CLOCK = re.compile(r"\b\d{1,2}:\d{2}(:\d{2})?( ?[ap]m)?\b")

def normalise(title):
    t = (title or "").lower().replace("*", "").replace("\u200b", "")
    t = re.sub(r"\((app|web)\)", " ", t)
    t = re.sub(r"\(\d+\+?\)", " ", CLOCK.sub(" ", t))
    return " ".join(BROWSERS.sub("", t.strip()).split())

# ---- Code rules --------------------------------------------------------------
# Deliberately narrow: only desktop apps whose use is work whatever is open in them.
RULES = (
    (re.compile(r"^(windows explorer|file explorer|windows shell experience host|application frame host|"
                r"search|start|windows start experience host|task manager|spaculusworktracker) \(app\)", re.I), "other"),
    (re.compile(r"^(visual studio code|microsoft visual studio[^(]*|ssms[^(]*|sql server management studio[^(]*|"
                r"pgadmin[^(]*|android studio[^(]*|postman|windows terminal|windows powershell|windows command processor) \(app\)", re.I), "coding"),
    (re.compile(r"^mattermost[^(]* \(app\)", re.I), "chat_docs"),
)
# The kind of input to expect, for apps whose label still needs the model.
TYPES = (
    (re.compile(r"^(code|cursor|devenv|datagrip|dbeaver[^(]*|mysql workbench[^(]*) \(app\)", re.I), "coding"),
    (re.compile(r"^(figma|adobe [^(]*|photoshop|illustrator|coreldraw[^(]*) \(app\)", re.I), "design"),
)

def rule(title):
    """(label, type) when code is sure, otherwise None."""
    title = (title or "").replace("*", "").strip()
    # pieces() keeps an idle row only when it is a call within the meeting limit.
    if title.startswith("Idle (app)"): return "work", "meeting"
    if w.BLANK.search(title): return "work", "other"
    return next((("work", kind) for pattern, kind in RULES if pattern.search(title)), None)

def app_type(title):
    return next((kind for pattern, kind in TYPES if pattern.search((title or "").replace("*", ""))), None)

# ---- Saved labels ------------------------------------------------------------
def version():
    """Model labels are reused only while the prompt and the model stay the same."""
    return hashlib.sha1((w.PROMPT + config.MODEL).encode()).hexdigest()[:10]

def _db():
    path = Path(config.LABEL_DB)
    if not path.is_absolute(): path = Path(__file__).resolve().parents[2] / path
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path, timeout=10)
    c.executescript("""CREATE TABLE IF NOT EXISTS labels(department TEXT, title TEXT, label TEXT, type TEXT,
          source TEXT, review INTEGER, version TEXT, PRIMARY KEY(department, title, source));
        CREATE TABLE IF NOT EXISTS vectors(model TEXT, text TEXT, vector TEXT, PRIMARY KEY(model, text));""")
    return c

def save(department, title, label, kind, source="model", review=False):
    with closing(_db()) as c, c:
        c.execute("INSERT OR REPLACE INTO labels VALUES(?,?,?,?,?,?,?)",
                  (department or "", normalise(title), label, kind, source, int(review), version()))

def forget(department, title):
    """Removes a person's correction."""
    with closing(_db()) as c, c:
        c.execute("DELETE FROM labels WHERE department=? AND title=? AND source='human'",
                  (department or "", normalise(title)))

def saved(department):
    """{normalised title: (label, type, source, review)}. A correction wins over the model."""
    with closing(_db()) as c:
        rows = c.execute("""SELECT title, label, type, source, review FROM labels
            WHERE department=? AND (source='human' OR version=?) ORDER BY source='human'""",
                         (department or "", version())).fetchall()
    return {t: (label, kind, source, bool(review)) for t, label, kind, source, review in rows}

# ---- Similarity --------------------------------------------------------------
def tokens(text): return re.findall(r"[a-z0-9]+", text.lower())

def bm25(query, doc, docs_with, n, average, k=1.5, b=0.75):
    count, out = Counter(doc), 0.0
    for t in set(query):
        f = count[t]
        if f:
            idf = math.log(1 + (n - docs_with[t] + 0.5) / (docs_with[t] + 0.5))
            out += idf * f * (k + 1) / (f + k * (1 - b + b * len(doc) / average))
    return out

class Corpus:
    def __init__(self, texts):
        docs = [tokens(t) for t in texts]
        self.n = len(docs) or 1
        self.average = sum(map(len, docs)) / self.n or 1
        self.docs_with = Counter(t for d in docs for t in set(d))

    def share(self, query, doc):
        """BM25 of doc for query, divided by the query's score against itself, so it runs from 0 to 1."""
        q = tokens(query)
        own = bm25(q, q, self.docs_with, self.n, self.average)
        return min(1.0, bm25(q, tokens(doc), self.docs_with, self.n, self.average) / own) if own else 0.0

    def keyword(self, a, b):
        """The lower of both directions, so a short title inside a long one does not count as the same."""
        return min(self.share(a, b), self.share(b, a))

def cosine(a, b):
    size = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / size if size else 0.0

def vectors(texts, ask_model=True):
    """{text: embedding} for those that are saved or can be made now."""
    texts = list(dict.fromkeys(t for t in texts if t))
    out = {}
    with closing(_db()) as c:
        for t in texts:
            row = c.execute("SELECT vector FROM vectors WHERE model=? AND text=?", (config.EMBED_MODEL, t)).fetchone()
            if row: out[t] = json.loads(row[0])
    new = [t for t in texts if t not in out]
    if not new or not ask_model: return out
    try:
        r = httpx.post(f"{config.OLLAMA_URL}/api/embed", json=dict(model=config.EMBED_MODEL, input=new),
                       timeout=config.TIMEOUT)
        r.raise_for_status()
        made = dict(zip(new, r.json()["embeddings"]))
    except Exception as e:
        logging.warning("embedding unavailable (ollama pull %s): %s", config.EMBED_MODEL, e)
        return out
    with closing(_db()) as c, c:
        c.executemany("INSERT OR REPLACE INTO vectors VALUES(?,?,?)",
                      [(config.EMBED_MODEL, t, json.dumps(v)) for t, v in made.items()])
    out.update(made)
    return out

def near(title, known):
    """The saved (label, type, ..) of a title that passes BOTH similarity limits.
    Only model and human labels are saved, so a near match never seeds another."""
    title = normalise(title)
    corpus = Corpus([*known, title])
    close = [t for t in known if corpus.keyword(title, t) >= config.NEAR_KEYWORD]
    if not close: return None
    v = vectors([title, *close])
    if title not in v: return None
    score, best = max(((cosine(v[title], v[t]), t) for t in close if t in v), default=(0, None))
    return known[best] if score >= config.NEAR_SEMANTIC else None

# ---- The whole order ---------------------------------------------------------
def _result(label, kind, source, review=False, title=""):
    return dict(label=label, type=app_type(title) or kind or "other", source=source, review=review)

def resolve(items, ask_model):
    """{key: dict(label, type, source, review)} for every item, or None when any is still unlabelled."""
    out, rest, stores = {}, [], {}
    for x in items:
        key = x["key"]
        department, title = key[0], key[2]
        known = stores.setdefault(department, saved(department))
        hit = known.get(normalise(title))
        if hit and hit[2] == "human": out[key] = _result(hit[0], hit[1], "correction", title=title)
        elif r := rule(title): out[key] = dict(label=r[0], type=r[1], source="rule", review=False)
        elif hit: out[key] = _result(hit[0], hit[1], "saved", hit[3], title)
        elif key in w._cache:
            kind, review, source = w._meta.get(key, ("other", False, "saved"))
            out[key] = _result(w._cache[key], kind, source, review, title)
        elif ask_model and (hit := near(title, known)):
            w._cache[key] = hit[0]
            w._meta[key] = (hit[1], hit[3], "near match")
            out[key] = _result(hit[0], hit[1], "near match", hit[3], title)
        else: rest.append(x)
    if not rest: return out
    if not ask_model: return None
    answered = w._label(rest)
    # Save what the model did answer, even when a later batch failed.
    fresh = []
    for x in rest:
        key = x["key"]
        if key not in w._cache: continue
        kind, review, source = w._meta.get(key, ("other", False, "model"))
        if source == "model":
            save(key[0], key[2], w._cache[key], kind, review=review)
            fresh.append(normalise(key[2]))
        out[key] = _result(w._cache[key], kind, source, review, key[2])
    if not answered: return None
    vectors(fresh)  # ready for the next near match
    return out
