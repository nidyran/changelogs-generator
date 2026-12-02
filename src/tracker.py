"""Issue-tracker layer: the title of each ticket, read from the tracker's REST API and cached in paths.trackerCache
(default out/tracker-data-cache.json) as {ticket ID: title}, null for a ticket the tracker does not know. A ticket is
fetched once, then read from the cache. fetch.py loads the titles of the tickets named by the commits; enrich.py adds a
ticket's title to its prompts when the cache has one.

Config, tracker.api (no tracker.api: no titles, nothing is fetched):
  url      ticket URL, {id} replaced by the ticket ID
  headers  request headers; ${VAR} / ${VAR:-default} are read from the environment (e.g. the API token)
  name     dotted path of the ticket title in the JSON reply (e.g. "name", "fields.summary")
  workers  parallel requests (default 4: trackers limit the request rate)
IDs starting with tracker.exemptPrefixes, and ticketless changes ("commit:<sha>"), are never fetched.
A ticket the tracker does not know (HTTP 404) is cached as null and not asked again. So is a ticket the tracker refuses
(HTTP 401/403) when its prefix was never read but another prefix was: some trackers refuse an unknown ID prefix (a typo
like TFM-1 for PTFM-1) with 401 instead of 404. A refusal for a prefix already read, or before any ticket was read, is a
wrong token: Tracker.get raises SystemExit; fetch_titles then stops loading titles and fetch goes on without them.
"""
import concurrent.futures, json, os, re, sys, threading, time, urllib.error, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import path, load, save, eta, log, VERBOSE


def cache_path(cfg):
    """The tracker title file: paths.trackerCache, else out/tracker-data-cache.json, relative to the config file's folder."""
    return path(cfg, "trackerCache")


def expand(s):
    """${VAR} / ${VAR:-default} from the environment; an unset variable without default stops the run."""
    def var(m):
        v = os.environ.get(m.group(1)) or m.group(2)
        if v is None:
            raise SystemExit(f"tracker.api uses ${{{m.group(1)}}}, which is not set: set it, or remove tracker.api from the config")
        return v
    return re.sub(r"\$\{(\w+)(?::-([^}]*))?\}", var, s)


def field(obj, dotted):
    """The value at a dotted path ("fields.summary") of a JSON reply; "" when missing."""
    for k in (dotted or "").split("."):
        obj = obj.get(k) if isinstance(obj, dict) else None
    return obj if isinstance(obj, str) else ""


def load_titles(cfg):
    """{ticket ID: title or None} from paths.trackerCache; an older cache entry ({name, desc, at} or {notFound}) gives its name."""
    out = {}
    for k, v in load(cache_path(cfg), {}).items():
        if isinstance(v, dict):
            v = None if v.get("notFound") else (v.get("name") or None)
        out[k] = v if isinstance(v, str) and v.strip() else None
    return out


class Refused(Exception):
    """HTTP 401/403 from tracker.api: a wrong token, or an unknown ID prefix on some trackers."""


class Tracker:
    def __init__(self, cfg):
        trk = cfg.get("tracker") or {}
        self.api = trk.get("api")
        self.exempt = ("commit:", *(trk.get("exemptPrefixes") or ()))
        self.retries = (cfg.get("llm") or {}).get("retries", 3)
        self.path = cache_path(cfg)
        self.cache = load_titles(cfg)
        self.lock = threading.Lock()
        self.headers = None  # expanded on the first fetch: a run that finds every ticket cached needs no token

    def wanted(self, tid):
        return bool(self.api) and not tid.startswith(self.exempt)

    def get(self, tid):
        """-> the title of a ticket (cached, else fetched and cached); None without a title for it."""
        if not self.wanted(tid):
            return None
        with self.lock:
            if tid in self.cache:
                return self.cache[tid]
        try:
            title = self.fetch(tid)
        except Refused as e:
            with self.lock:
                read = {k.split("-")[0] for k, v in self.cache.items() if v}
            if not read or tid.split("-")[0] in read:
                raise SystemExit(f"tracker.api refused the request ({e}): check the token in tracker.api.headers")
            if VERBOSE: print(f"{tid}: refused ({e}); prefix never read, cached as not found", flush=True)
            title = None
        with self.lock:
            self.cache[tid] = title
            save(self.path, self.cache)  # after each ticket, so a stopped run keeps what it fetched
        return title

    def fetch(self, tid):
        """-> the ticket's title ("" when the reply has none), None when the tracker does not know it."""
        if self.headers is None:
            self.headers = {k: expand(v) for k, v in self.api.get("headers", {}).items()}
        req = urllib.request.Request(self.api["url"].replace("{id}", tid), headers={"Accept": "application/json", **self.headers})
        err, attempt, limited = "", 0, 0
        while attempt <= self.retries:
            wait = 5 * (attempt + 1)
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    res = json.load(r)
                return field(res, self.api.get("name", "name")).strip() or None
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                err = f"HTTP {e.code} {e.read().decode(errors='replace')[:200]}"
                if e.code in (401, 403):
                    raise Refused(err)
                if e.code == 429 and limited < 30:  # rate limited: wait as told (Retry-After seconds, or X-RateLimit-Reset epoch)
                    limited += 1
                    reset = e.headers.get("Retry-After") or str(max(0, int(e.headers.get("X-RateLimit-Reset") or 0) - int(time.time())))
                    time.sleep(min(max(int(reset or 0), 1), 120)); continue
            except (urllib.error.URLError, OSError, ValueError) as e:
                err = f"{type(e).__name__}: {e}"
            attempt += 1
            if attempt <= self.retries:
                time.sleep(wait)
        raise RuntimeError(f"{tid}: tracker request failed after {self.retries} retries: {err}")


def fetch_titles(cfg, ids):
    """Load the titles of the given tickets that are not cached yet, in parallel (tracker.api.workers).
    -> {loaded, notFound, failed, stopped}. Titles only add to the prompts, so nothing here stops the run: a failed request
    is counted and the others go on; an unset or refused token stops the loading (stopped = why) and fetch goes on."""
    t = Tracker(cfg)
    done = dict(loaded=0, notFound=0, failed=0, stopped=None)
    if not t.api:
        log("tracker: no tracker.api in the config, no ticket titles")
        return done
    todo = [i for i in dict.fromkeys(ids) if t.wanted(i) and i not in t.cache]
    log(f"tracker: {len(todo)} ticket title(s) to load from {(cfg.get('tracker') or {}).get('name') or 'the tracker'} "
        f"({t.api.get('workers', 4)} parallel); {len(t.cache)} cached in {os.path.relpath(t.path)}")
    t0, step, lock = time.monotonic(), max(1, len(todo) // 10), threading.Lock()

    def one(n, i):
        if done["stopped"]:
            return
        try:
            title = t.get(i)
        except RuntimeError as e:
            with lock: log(f"  {e}"); done["failed"] += 1
            return
        except SystemExit as e:  # token unset or refused: every other request would fail the same way
            with lock:
                if not done["stopped"]:
                    done["stopped"] = str(e)
                    log(f"tracker: {e}\ntracker: going on without the titles not cached yet")
            return
        with lock:
            done["loaded" if title else "notFound"] += 1
            if VERBOSE:
                log(f"  [{n}/{len(todo)}] {i}: " + (repr(title[:80]) if title else "not found"))
            elif n % step == 0 or n == len(todo):  # ten progress lines, not one per ticket
                log(f"  {eta(n, len(todo), t0)}: {done['loaded']} loaded, {done['notFound']} not found, {done['failed']} failed")

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, t.api.get("workers", 4))) as pool:
        list(pool.map(lambda x: one(*x), enumerate(todo, 1)))
    return done
