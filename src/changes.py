"""Grouping of commits into changes, exclusion patterns and backport detection.

Only commit metadata is used (sha, dates, subject, ancestry), never the content of a commit.
"""
import re
from collections import defaultdict
from difflib import SequenceMatcher
from common import vkey

DAY = 86400


def excluder(dedup, tickets=None):
    """subject -> the first pattern of dedup.excludePatterns found in it (case ignored), or None when the commit is kept.
    These patterns are the only reason to leave a non-merge commit out. A subject that names a ticket (tickets, the
    dedup.ticketPatterns) is always kept: the patterns need no guard of their own for ticket IDs, and a squash commit
    such as "Merge branch 'feature/ABC-1653' into 'support/4.1.x'" keeps its ticket on the page."""
    pats = [(p, re.compile(p, re.I)) for p in dedup.get("excludePatterns") or []]
    return lambda subject: None if tickets and tickets.findall(subject) else next((p for p, rx in pats if rx.search(subject.strip())), None)


def canonical(ticket):
    """ "abc 2416" / "ABC_428" / "abc-12" -> "ABC-2416" / "ABC-428" / "ABC-12"; anything else (e.g. "869fmwng2") as is."""
    m = re.fullmatch(r"([A-Za-z]+)[-_ ](\d+)", ticket)
    return f"{m.group(1).upper()}-{m.group(2)}" if m else ticket


class Tickets:
    """The ticket IDs of one repository, from dedup.ticketPatterns: a list of regexes, each with at most one capture
    group (the ID; without a group, the whole match). There is no default: every project names its own trackers, so a
    look-alike (SHA-256, SL-16) is never taken for a ticket. Same findall / sub as a compiled regex."""

    def __init__(self, patterns):
        if not isinstance(patterns, (list, tuple)) or not patterns or not all(isinstance(p, str) and p for p in patterns):
            raise ValueError("dedup.ticketPatterns must list at least one regex matching the ticket IDs of the repository "
                             "(one capture group = the ID)")
        self.rxs = []
        for p in patterns:
            rx = re.compile(p)
            if rx.groups > 1:
                raise ValueError(f"dedup.ticketPatterns: {p!r} has {rx.groups} capture groups, at most one (the ticket ID) is allowed")
            self.rxs.append(rx)

    def findall(self, text):
        """The ticket IDs in text, in a single spelling: an ID written as letters, a separator and digits ("abc 2416",
        "ABC_428", "abc-12", matched by a case-insensitive pattern) becomes "ABC-2416"; any other ID is kept as written."""
        return [canonical(m.group(1) if rx.groups else m.group(0)) for rx in self.rxs for m in rx.finditer(text)]

    def sub(self, repl, text):
        for rx in self.rxs:
            text = rx.sub(repl, text)
        return text


def norm(subject, ticket_re):
    """The commit message used for matching: no conventional-commit prefix, ticket IDs, case or punctuation."""
    s = re.sub(r"^\w+(\([^)]*\))?!?:\s*", "", subject)
    return re.sub(r"[^a-z0-9]+", " ", ticket_re.sub("", s).lower()).strip()


PORT_LEAD = re.compile(r"^(?:back ?port(?:ed)?|cherry pick(?:ed)?)\s+(?:of\s+)?")
PORT_TAIL = re.compile(r"\s+(?:to|into|in|for)\s+\d+(?:\s+\d+)*(?:\s+x)?$")


def unport(msg):
    """-> (msg without the backport wording, whether it had it): "backport X to 4 1 x" is a port of "X". A message
    that merely ends in a version ("fix login in 4 1 x") is not touched: the leading "backport" must be there."""
    m = PORT_LEAD.match(msg)
    return (PORT_TAIL.sub("", msg[m.end():]), True) if m else (msg, False)


def similar(a, b, threshold):
    """Two normalized commit messages say the same: equal, or (threshold < 1) a difflib ratio of at least threshold."""
    return bool(a and b) and (a == b or (threshold < 1 and SequenceMatcher(None, a, b).ratio() >= threshold))


class Changes:
    """Commits grouped into changes: same commit (sha), same ticket, or a similar message.

    Messages match when both commits were authored at the same second (a cherry-pick keeps the author date) with the same
    message, or, from min_words words on, when authored within max_days of the change's first commit with the same or a
    similar message (difflib ratio >= similarity, config dedup.similarity; 1 = equal messages only). Two changes that both
    have tickets are never joined by their message."""

    def __init__(self, ticket_re, min_words, max_days, similarity=1.0):
        self.ticket_re, self.min_words, self.max_days, self.similarity = ticket_re, min_words, max_days, similarity
        self.entries = []
        self.by_word = defaultdict(dict)      # word of a change's first message -> {id(change): change}, for similar messages
        self.by_sha, self.by_ticket = {}, {}
        self.by_message = defaultdict(dict)   # message -> {id(change): change}
        self.by_authored = defaultdict(dict)  # (message, author time) -> {id(change): change}
        self.info = {}                        # sha -> (tickets, message, author time)
        self.msgs = defaultdict(list)         # id(change) -> [(message, author time, backport wording)] of every commit joined
        self.where = defaultdict(list)        # sha -> versions whose range contains it
        self.how, self.hit, self.near = "", 0.0, None  # why the last commit joined a change or started one (see _find)

    def _find(self, sha, tickets, msg, authored, ported=False):
        """The change a commit belongs to, else None. self.how says why (or why not), for the change's "why" lines."""
        first_of = lambda e: e["commits"][0][:9]
        if sha in self.by_sha:
            self.how = "same commit (sha) already seen in another version range"
            return self.by_sha[sha]
        for t in tickets:
            if t in self.by_ticket:
                te = self.by_ticket[t]
                how = f"same ticket {t} as the change of {first_of(te)}"
                other = self._by_message(tickets, msg, authored, "", ported) if msg else None  # a ticketless change saying the same
                if other is None or other is te:
                    self.how = how
                    return te
                keep, drop = sorted((te, other), key=self.entries.index)
                self.how = f"{how}, and {self.how}: the two changes are one, merged into the change of {first_of(keep)}"
                self._merge(keep, drop)
                return keep
        return self._by_message(tickets, msg, authored, f"ticket(s) {', '.join(tickets)} not seen before" if tickets else "no ticket", ported)

    def _merge(self, keep, drop):
        """One change absorbs another (found by ticket and by message): commits, tickets, versions, authors, why; the lookups follow."""
        keep["tickets"] = sorted({*keep["tickets"], *drop["tickets"]})
        keep["commits"] += drop["commits"]
        self.msgs[id(keep)] += self.msgs.pop(id(drop), [])
        keep["subjects"] += [s for s in drop["subjects"] if s not in keep["subjects"]]
        keep["authors"] += [a for a in drop["authors"] if a not in keep["authors"]]
        keep["also"] += [v for v in [drop["version"], *drop["also"]] if v != keep["version"] and v not in keep["also"]]
        keep["why"] += [f"merged with the change of {drop['commits'][0][:9]} (version {drop['version']}):"] + drop["why"]
        self.entries.remove(drop)
        for index in (self.by_sha, self.by_ticket):
            for k, v in index.items():
                if v is drop:
                    index[k] = keep
        for index in (self.by_message, self.by_authored, self.by_word):
            for inner in index.values():
                if id(drop) in inner:
                    del inner[id(drop)]
                    inner[id(keep)] = keep

    def _by_message(self, tickets, msg, authored, tk, ported=False):
        """The change a commit joins by its message (same author time, equal or similar), else None; self.how says why or why not.
        With tickets, only changes without ticket are candidates. tk: how the commit's tickets were found, for the reason text."""
        first_of = lambda e: e["commits"][0][:9]
        if not msg:
            self.how = f"{tk}; no message left after normalization, nothing to compare"
            return None
        for e in self.by_authored[msg, authored].values():
            if not (tickets and e["tickets"]):
                self.how = f"same message and same author time as {first_of(e)} (cherry-pick)"
                return e
        if len(msg.split()) < self.min_words:
            self.how = f"{tk}; message has {len(msg.split())} word(s) < dedup.subjectMinWords {self.min_words}: no message match tried"
            return None
        fits = lambda e: not (tickets and e["tickets"])
        for e in self.by_message[msg].values():
            if fits(e) and any(m == msg and self._timely(e, authored, ported, p) for m, _, p in self.msgs[id(e)]):
                self.how = f"same message as {first_of(e)}, within dedup.subjectMaxDays {self.max_days}"
                return e
        if self.similarity >= 1:
            self.how = f"{tk}; no equal message (dedup.similarity 1: equal messages only)"
            return None
        e = self._most_similar(msg, authored, ported, fits)
        if e:
            self.how = f"similar message to {first_of(e)} (ratio {self.hit:.2f} >= dedup.similarity {self.similarity}): {self.hit_msg!r}"
        elif self.near:
            r, other, sha1, why = self.near
            self.how = f"{tk}; closest message {sha1}: {other!r} " + (f"ratio {r:.2f} < dedup.similarity {self.similarity}" if r is not None else f"not comparable ({why})")
        else:
            self.how = f"{tk}; no other change shares a rare word with this message"
        return e

    def _timely(self, e, authored, ported, other_ported):
        """A message of change e may be compared: authored within max_days of the change's first commit, or either side
        is worded as a backport ("backport X to 4 1 x"): a port comes whenever the team ports, months after the original."""
        return ported or other_ported or abs(authored - self.info[e["commits"][0]][2]) <= self.max_days * DAY

    def _most_similar(self, msg, authored, ported, ok):
        """The change with the message most similar to msg (at least dedup.similarity; every message of a change counts,
        not only its first), oldest on a tie. ok: a change that may take the commit (ticket rule).
        Candidates share one of msg's three rarest words: a similar message differs in a word or two at most.
        self.hit / self.hit_msg: the winner's ratio and message; self.near: (ratio or None, message, sha, why) of the closest change that did not match."""
        words = sorted((w for w in set(msg.split()) if w in self.by_word), key=lambda w: (len(self.by_word[w]), w))[:3]  # words no change has can match nothing
        cands = {k: e for w in words for k, e in self.by_word.get(w, {}).items()}
        best, best_ratio, self.hit, self.hit_msg, self.near = None, 0.0, 0.0, "", None
        for e in sorted(cands.values(), key=lambda e: self.info[e["commits"][0]][2]):
            first = self.info[e["commits"][0]][1]
            seen = [(SequenceMatcher(None, msg, m).ratio(), m) for m, _, p in self.msgs[id(e)] if self._timely(e, authored, ported, p)]
            if not ok(e) or not seen:
                if self.near is None:
                    self.near = (None, first, e["commits"][0][:9], "both changes have tickets, or authored more than dedup.subjectMaxDays apart")
                continue
            ratio, shown = max(seen)
            if ratio >= self.similarity:
                if ratio > best_ratio:
                    best, best_ratio, self.hit_msg = e, ratio, shown
            elif self.near is None or (self.near[0] or 0) < ratio:
                self.near = (ratio, shown, e["commits"][0][:9], "")
        self.hit = best_ratio
        return best

    def add(self, version, sha, day, authored, subject, typ, title):
        """Add a commit (authored: epoch seconds) -> (its change, whether the change is new)."""
        tickets = sorted(set(self.ticket_re.findall(subject)))
        msg, ported = unport(norm(subject, self.ticket_re))
        self.how = ""
        e = self._find(sha, tickets, msg, authored, ported)
        new = e is None
        if new:
            e = dict(version=version, type=typ, tickets=tickets, title=title.strip() or subject.strip() or "(no commit message)",
                     subjects=[subject], commits=[], date=day, authors=[], also=[], why=[])
            self.entries.append(e)
        elif set(tickets) - set(e["tickets"]):
            # a ticketless change whose ported commit names the ticket, or a change found through one of its tickets
            # by a commit that also names another: keep every ticket, none is dropped from the page
            e["tickets"] = sorted({*e["tickets"], *tickets})
        if version != e["version"] and version not in e["also"]:
            e["also"].append(version)
        if version not in self.where[sha]:
            self.where[sha].append(version)
        e.setdefault("why", []).append(
            f"{sha[:9]} in {version} ({subject!r}; tickets: {', '.join(tickets) or 'none'}; message: {msg!r}): "
            + ("new change" if new else "joined") + f" - {self.how}")
        if sha in self.by_sha:
            return e, new
        e["commits"].append(sha)
        if subject not in e["subjects"]:
            e["subjects"].append(subject)
        self.by_sha[sha] = e
        self.info[sha] = (tickets, msg, authored)
        for t in tickets:
            self.by_ticket.setdefault(t, e)
        if msg:
            self.msgs[id(e)].append((msg, authored, ported))
            if len(msg.split()) >= self.min_words:
                for w in set(msg.split()):
                    self.by_word[w][id(e)] = e
            self.by_message[msg][id(e)] = e
            self.by_authored[msg, authored][id(e)] = e
        return e, new

    def related(self, h1, h2):
        """Two commits are the same work: by ticket when both name tickets (one in common), else by a similar message."""
        return self.relation(h1, h2)[0]

    def relation(self, h1, h2):
        """-> (related, why): the verdict of related() with the reason, for the log and the page."""
        (t1, m1, _), (t2, m2, _) = self.info[h1], self.info[h2]
        if t1 and t2:
            common = sorted(set(t1) & set(t2))
            return bool(common), (f"both have tickets, shared: {', '.join(common)}" if common
                                  else f"both have tickets ({', '.join(t1)} / {', '.join(t2)}), none in common: messages are not compared")
        ratio = SequenceMatcher(None, m1, m2).ratio() if m1 and m2 else 0.0
        ok = similar(m1, m2, self.similarity)
        return ok, (f"{'one has' if t1 or t2 else 'neither has'} a ticket: messages compared, ratio {ratio:.2f} "
                    f"{'>=' if ok else '<'} dedup.similarity {self.similarity}")

    def backports(self, e, line_of, history, why=None):
        """{version: [versions of newer lines it was ported from]}, {} when nothing in the change is a backport.

        A commit is a backport when a newer line has another, related commit (same ticket; when either has no ticket, a
        similar message), and neither line's history contains the other's commit. Inherited commits (in the history of
        both lines), and fixes merged from a support branch into a newer line, are therefore not backports.
        line_of: version -> line; history: line -> set of the shas reachable from that line (at least those of the ranges).
        why: optional list that receives one line per examined pair of commits and line, with the verdict and the reason."""
        note = why.append if why is not None else (lambda s: None)
        lines = {line_of[v] for v in (e["version"], *e["also"])}
        if len(lines) < 2:
            note(f"backport check: skipped, the change ships in one line only ({', '.join(sorted(lines))})")
            return {}
        out = defaultdict(set)
        for h1 in e["commits"]:
            for h2 in e["commits"]:
                if h1 == h2:
                    continue
                ok, reason = self.relation(h1, h2)
                if not ok:
                    note(f"{h1[:9]} vs {h2[:9]}: not related - {reason}")
                    continue
                for a in {line_of[v] for v in self.where[h1]}:
                    for b in {line_of[v] for v in self.where[h2]}:
                        pair = f"{h1[:9]} (line {a}) as a port of {h2[:9]} (line {b}): related - {reason}; "
                        if not vkey(a) or not vkey(b):  # an environment branch (line "qa") is neither a source nor a target of a port
                            note(pair + f"not a backport, line {a if not vkey(a) else b} is an environment branch")
                            continue
                        if vkey(b) <= vkey(a):
                            if a != b: note(pair + f"not a backport, line {b} is not newer than {a}")
                            continue
                        if h1 in history[b]:
                            note(pair + f"not a backport, {h1[:9]} is in the history of line {b} (inherited or merged)")
                        elif h2 in history[a]:
                            note(pair + f"not a backport, {h2[:9]} is in the history of line {a} (inherited or merged)")
                        else:
                            sources = {w for w in self.where[h2] if line_of[w] == b}
                            note(pair + f"BACKPORT in {', '.join(v for v in self.where[h1] if line_of[v] == a)} from {', '.join(sorted(sources, key=vkey))}")
                            for v in self.where[h1]:
                                if line_of[v] == a:
                                    out[v] |= sources
        if not out:
            note("backport check: no commit of the change is a backport")
        return {v: sorted(ws, key=vkey) for v, ws in out.items()}
