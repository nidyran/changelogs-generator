"""Issue-tracker layer: the name and description of each ticket, read from the tracker's REST API and cached in
paths.trackerCache (default out/tracker-data-cache.json), keyed by ticket ID. A ticket is fetched once, then read from
the cache. enrich.py passes this data to the LLM with the merge requests and commit messages.

Config, tracker.api (no tracker.api: no tracker data, nothing is fetched):
  url      ticket URL, {id} replaced by the ticket ID
  headers  request headers; ${VAR} / ${VAR:-default} are read from the environment (e.g. the API token)
  name     dotted path of the ticket name in the JSON reply (e.g. "name", "fields.summary")
  desc     dotted path of the ticket description (e.g. "text_content", "fields.description")
  workers  parallel requests of the `tracker` step (default 4: trackers limit the request rate)
IDs starting with tracker.exemptPrefixes, and ticketless changes ("commit:<sha>"), are never fetched.
A ticket the tracker does not know (HTTP 404) is cached as {"notFound": true} and not asked again. So is a ticket the
tracker refuses (HTTP 401/403) when its prefix was never read but another prefix was: some trackers refuse an
unknown ID prefix (a typo like TFM-1 for PTFM-1) with 401 instead of 404. A refusal for a prefix already read,
or before any ticket was read, is a wrong token: the run stops.

Usage (step `tracker`: loads every changelog ticket not cached yet; enrich also fetches the ones it needs):
  python src/tracker.py [IDs...] [--refresh]
"""
import argparse, concurrent.futures, datetime, json, os, re, sys, threading, time, urllib.error, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import time
from common import config, config_path, load, save, load_doc, eta, VERBOSE


def cache_path(cfg):
    """The tracker data file: paths.trackerCache, else out/tracker-data-cache.json, relative to the config file's folder."""
    return os.path.join(os.path.dirname(config_path()), cfg["paths"].get("trackerCache", "out/tracker-data-cache.json"))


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


class Refused(Exception):
    """HTTP 401/403 from tracker.api: a wrong token, or an unknown ID prefix on some trackers."""


class Tracker:
    def __init__(self, cfg, refresh=False):
        trk = cfg.get("tracker") or {}
        self.api, self.refresh, self.max = trk.get("api"), refresh, (cfg.get("llm") or {}).get("maxTextChars", 4000)
        self.exempt = ("commit:", *(trk.get("exemptPrefixes") or ()))
        self.retries = (cfg.get("llm") or {}).get("retries", 3)
        self.path = cache_path(cfg)
        self.cache = load(self.path, {})
        self.lock = threading.Lock()
        self.headers = None  # expanded on the first fetch: a run that finds every ticket cached needs no token

    def wanted(self, tid):
        return bool(self.api) and not tid.startswith(self.exempt)

    def get(self, tid):
        """-> {name, desc} of a ticket (cached, else fetched and cached); None without tracker data for it."""
        if not self.wanted(tid):
            return None
        with self.lock:
            rec = None if self.refresh else self.cache.get(tid)
        if rec is None:
            try:
                rec = self.fetch(tid)
            except Refused as e:
                with self.lock:
                    read = {k.split("-")[0] for k, v in self.cache.items() if not v.get("notFound")}
                if not read or tid.split("-")[0] in read:
                    raise SystemExit(f"tracker.api refused the request ({e}): check the token in tracker.api.headers")
                if VERBOSE: print(f"{tid}: refused ({e}); prefix never read, cached as not found", flush=True)
                rec = dict(notFound=True, refused=True, at=datetime.datetime.now().isoformat(timespec="seconds"))
            with self.lock:
                self.cache[tid] = rec
                save(self.path, self.cache)  # after each ticket, so a stopped run keeps what it fetched
        return None if rec.get("notFound") else rec

    def fetch(self, tid):
        if self.headers is None:
            self.headers = {k: expand(v) for k, v in self.api.get("headers", {}).items()}
        req = urllib.request.Request(self.api["url"].replace("{id}", tid), headers={"Accept": "application/json", **self.headers})
        at, err, attempt, limited = lambda: datetime.datetime.now().isoformat(timespec="seconds"), "", 0, 0
        while attempt <= self.retries:
            wait = 5 * (attempt + 1)
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    res = json.load(r)
                return dict(name=field(res, self.api.get("name", "name")).strip(),
                            desc=field(res, self.api.get("desc", "description")).strip()[:self.max], at=at())
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return dict(notFound=True, at=at())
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--refresh", action="store_true", help="fetch again the tickets already cached")
    a = ap.parse_args()
    cfg = config()
    t = Tracker(cfg, a.refresh)
    if not t.api:
        print("no tracker.api in the config: no tracker data to load"); return
    doc = load_doc(cfg)
    ids = a.ids or list(dict.fromkeys(k["id"] for r in doc.get("releases") or [] for k in r["tickets"]))
    todo = [i for i in ids if t.wanted(i) and (a.refresh or i not in t.cache)]
    print(f"{len(todo)} ticket(s) to load from {cfg['tracker'].get('name', 'the tracker')} "
          f"({'refresh: ignoring the cache' if a.refresh else 'only those not cached'}, {t.api.get('workers', 4)} parallel); "
          f"{len(t.cache)} in {os.path.relpath(t.path)}", flush=True)
    t0, step = time.monotonic(), max(1, len(todo) // 10)
    done, lock = dict(ok=0, notFound=0, failed=0), threading.Lock()

    def one(n, i):
        try:
            rec = t.get(i)
        except RuntimeError as e:
            with lock: print(f"  {e}", flush=True); done["failed"] += 1
            return
        with lock:
            done["ok" if rec else "notFound"] += 1
            if VERBOSE:
                print(f"[{n}/{len(todo)}] {i}: " + (f"{rec['name'][:80]!r}, {len(rec['desc'])} chars of description" if rec else "not found"), flush=True)
            elif n % step == 0 or n == len(todo):  # ten progress lines, not one per ticket
                print(f"  {eta(n, len(todo), t0)}: {done['ok']} loaded, {done['notFound']} not found, {done['failed']} failed", flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, t.api.get("workers", 4))) as pool:
        list(pool.map(lambda x: one(*x), enumerate(todo, 1)))
    print(f"done: {done['ok']} loaded, {done['notFound']} not found, {done['failed']} failed; {len(t.cache)} in {os.path.relpath(t.path)}")
    if done["failed"]: sys.exit(1)


if __name__ == "__main__":
    main()
