"""Grouping of commits into changes, exclusion patterns and backport detection.

Only commit metadata is used (sha, dates, subject, ancestry), never the content of a commit.
"""
import re
from collections import defaultdict
from common import vkey

DAY = 86400


def excluder(dedup):
    """subject -> the first pattern of dedup.excludePatterns found in it (case ignored), or None when the commit is kept.
    These patterns are the only reason to leave a non-merge commit out."""
    pats = [(p, re.compile(p, re.I)) for p in dedup.get("excludePatterns") or []]
    return lambda subject: next((p for p, rx in pats if rx.search(subject.strip())), None)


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
        return [m.group(1) if rx.groups else m.group(0) for rx in self.rxs for m in rx.finditer(text)]

    def sub(self, repl, text):
        for rx in self.rxs:
            text = rx.sub(repl, text)
        return text


def norm(subject, ticket_re):
    """The commit message used for matching: no conventional-commit prefix, ticket IDs, case or punctuation."""
    s = re.sub(r"^\w+(\([^)]*\))?!?:\s*", "", subject)
    return re.sub(r"[^a-z0-9]+", " ", ticket_re.sub("", s).lower()).strip()


class Changes:
    """Commits grouped into changes: same commit (sha), same ticket, or same message.

    Messages match when both commits were authored at the same second (a cherry-pick keeps the author date), or, from
    min_words words on, when authored within max_days of the change's first commit. Two changes that both have tickets
    are never joined by their message."""

    def __init__(self, ticket_re, min_words, max_days):
        self.ticket_re, self.min_words, self.max_days = ticket_re, min_words, max_days
        self.entries = []
        self.by_sha, self.by_ticket = {}, {}
        self.by_message = defaultdict(dict)   # message -> {id(change): change}
        self.by_authored = defaultdict(dict)  # (message, author time) -> {id(change): change}
        self.info = {}                        # sha -> (tickets, message, author time)
        self.where = defaultdict(list)        # sha -> versions whose range contains it

    def _find(self, sha, tickets, msg, authored):
        if sha in self.by_sha:
            return self.by_sha[sha]
        for t in tickets:
            if t in self.by_ticket:
                return self.by_ticket[t]
        if not msg:
            return None
        for e in self.by_authored[msg, authored].values():
            if not (tickets and e["tickets"]):
                return e
        if len(msg.split()) >= self.min_words:
            for e in self.by_message[msg].values():
                _, first_msg, first_time = self.info[e["commits"][0]]
                if not (tickets and e["tickets"]) and first_msg == msg and abs(authored - first_time) <= self.max_days * DAY:
                    return e
        return None

    def add(self, version, sha, day, authored, subject, typ, title):
        """Add a commit (authored: epoch seconds) -> (its change, whether the change is new)."""
        tickets, msg = sorted(set(self.ticket_re.findall(subject))), norm(subject, self.ticket_re)
        e = self._find(sha, tickets, msg, authored)
        new = e is None
        if new:
            e = dict(version=version, type=typ, tickets=tickets, title=title.strip() or subject.strip() or "(no commit message)",
                     subjects=[subject], commits=[], date=day, authors=[], also=[])
            self.entries.append(e)
        elif set(tickets) - set(e["tickets"]):
            # a ticketless change whose ported commit names the ticket, or a change found through one of its tickets
            # by a commit that also names another: keep every ticket, none is dropped from the page
            e["tickets"] = sorted({*e["tickets"], *tickets})
        if version != e["version"] and version not in e["also"]:
            e["also"].append(version)
        if version not in self.where[sha]:
            self.where[sha].append(version)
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
            self.by_message[msg][id(e)] = e
            self.by_authored[msg, authored][id(e)] = e
        return e, new

    def backports(self, e, line_of, history):
        """{version: [versions of newer lines it was ported from]}, {} when nothing in the change is a backport.

        A commit is a backport when a newer line has another commit with the same ticket or message, and neither line's
        history contains the other's commit. Inherited commits (in the history of both lines), and fixes merged from a
        support branch into a newer line, are therefore not backports.
        line_of: version -> line; history: line -> set of every sha reachable from that line."""
        if len({line_of[v] for v in (e["version"], *e["also"])}) < 2:
            return {}
        related = defaultdict(lambda: defaultdict(set))  # ticket or message -> line -> commits
        for h in e["commits"]:
            tickets, msg, _ = self.info[h]
            for key in [("T", t) for t in tickets] + ([("M", msg)] if msg else []):
                for v in self.where[h]:
                    related[key][line_of[v]].add(h)
        out = defaultdict(set)
        for lines in related.values():
            for a in lines:
                for b in lines:
                    if not vkey(a) or vkey(b) <= vkey(a):  # an environment branch (line "qa") is neither a source nor a target of a port
                        continue
                    ported, source = lines[a] - history[b], lines[b] - history[a]
                    if ported and source:
                        sources = {w for h in source for w in self.where[h] if line_of[w] == b}
                        for v in {v for h in ported for v in self.where[h] if line_of[v] == a}:
                            out[v] |= sources
        return {v: sorted(ws, key=vkey) for v, ws in out.items()}
