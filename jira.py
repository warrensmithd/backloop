"""Jira adapter. MockJira writes to data/jira_live.json and behaves like Jira's REST API
(create issue, transition, comment, search). A RealJira class would make the same calls over HTTP."""
import json, re, datetime as dt
from pathlib import Path
START = dt.date(2026, 9, 7)      # week 1 of the simulated quarter
def when(week): return f"Week {week} ({(START + dt.timedelta(weeks=week - 1)).strftime('%-d %b %Y')})"

FLOW = {"Proposed": ["Approved", "Rejected", "Parked"], "Parked": ["Approved", "Rejected", "Proposed"],
        "Rejected": ["Proposed"], "Approved": ["In Progress", "Parked", "Discovery"], "Discovery": ["In Progress", "Parked", "Rejected"], "In Progress": ["In Review"], "In Review": ["Done", "In Progress"], "Done": []}

class MockJira:
    def __init__(self, path, project="SW", start=200, reset=True):
        self.path, self.project, self.n = Path(path), project, start
        self.issues = {} if reset or not self.path.exists() else json.loads(self.path.read_text())
    def _save(self): self.path.write_text(json.dumps(self.issues, indent=1))
    def create(self, summary, description, labels, fields, week, issuetype="Story", parent=None, priority="Medium"):
        self.n += 1; key = f"{self.project}-{self.n}"
        self.issues[key] = dict(key=key, summary=summary, description=description, labels=labels, fields={**fields, "type": issuetype, "stage": "Proposed"},
                                type=issuetype, parent=parent, priority=priority,
                                status="Proposed", reporter="roadmap-bot", history=[(week, "created", "Proposed")], comments=[])
        self._save(); return key
    def set_priority(self, key, name): self.issues[key]["priority"] = name; self._save()
    def transition(self, key, to, week, by="roadmap-bot", note=""):
        i = self.issues[key]
        if to not in FLOW[i["status"]]: raise ValueError(f"{key}: {i['status']} -> {to} not allowed")
        i["history"].append((week, by, to)); i["status"] = to; i["fields"]["stage"] = to
        if note: i["comments"].append(f"{when(week)}: {note}")
        self._save()
    def set_fields(self, key, **f): self.issues[key]["fields"].update(f); self._save()
    def update_description(self, key, text): self.issues[key]["description"] = text; self._save()
    def comment(self, key, text, week): self.issues[key]["comments"].append(f"{when(week)}: {text}"); self._save()
    def status(self, key): return self.issues[key]["status"]
    def summary(self, key): return self.issues[key]["summary"]
    def comments(self, key): return list(self.issues[key]["comments"])
    def get_fields(self, key): return self.issues[key]["fields"]
    def search(self, label="ai-proposed"): return [i for i in self.issues.values() if label in i["labels"]]


class RealJira:
    """Same interface as MockJira, over Jira Cloud REST v3. Point it at a sandbox project.
    Env: JIRA_URL (https://you.atlassian.net), JIRA_EMAIL, JIRA_TOKEN, JIRA_PROJECT.
    Structured fields (code path, money at decision, costs) live in an issue property, 'backloop',
    so no custom fields or admin setup are needed. Workflow status names must match FLOW, or edit MAP."""
    MAP = {}  # e.g. {"Proposed": "To Do", "Approved": "Selected for Development"}
    def __init__(self, url=None, email=None, token=None, project=None):
        import os, requests
        self.url = (url or os.environ["JIRA_URL"]).rstrip("/"); self.project = project or os.environ["JIRA_PROJECT"]
        self.s = requests.Session(); self.s.auth = (email or os.environ["JIRA_EMAIL"], token or os.environ["JIRA_TOKEN"])
        self.s.headers.update({"Accept": "application/json", "Content-Type": "application/json"})
    def _r(self, m, path, **k):
        r = self.s.request(m, f"{self.url}/rest/api/3/{path}", **k); r.raise_for_status()
        return r.json() if r.content else None
    @staticmethod
    def _inline(line):
        """'*Label*: value  *Other*: value' -> bold labels with plain values, in Atlassian document format."""
        out, pos = [], 0
        for m in re.finditer(r"\*([^*]+)\*", line):
            if m.start() > pos: out.append({"type": "text", "text": line[pos:m.start()]})
            out.append({"type": "text", "text": m.group(1), "marks": [{"type": "strong"}]}); pos = m.end()
        if pos < len(line): out.append({"type": "text", "text": line[pos:]})
        return out or [{"type": "text", "text": " "}]
    @classmethod
    def _adf(cls, text):
        """Plain text with *Heading* lines, '- ' bullets and {code} blocks -> real Jira formatting."""
        content, bullets, code, in_code = [], [], [], False
        def flush():
            if bullets:
                content.append({"type": "bulletList", "content": [{"type": "listItem", "content": [
                    {"type": "paragraph", "content": cls._inline(b)}]} for b in bullets]}); bullets.clear()
        for line in text.split("\n"):
            if line.strip() == "{code}":
                if in_code:
                    content.append({"type": "codeBlock", "attrs": {"language": "diff"}, "content": [{"type": "text", "text": "\n".join(code) or " "}]}); code.clear()
                else: flush()
                in_code = not in_code; continue
            if in_code: code.append(line); continue
            if line.startswith("- "): bullets.append(line[2:]); continue
            flush()
            if not line.strip(): continue
            if re.fullmatch(r"\*[^*]+\*", line.strip()):
                content.append({"type": "heading", "attrs": {"level": 3}, "content": [{"type": "text", "text": line.strip()[1:-1]}]})
            else: content.append({"type": "paragraph", "content": cls._inline(line)})
        flush()
        return {"type": "doc", "version": 1, "content": content or [{"type": "paragraph", "content": [{"type": "text", "text": " "}]}]}
    def update_description(self, key, text):
        self._r("PUT", f"issue/{key}", json={"fields": {"description": self._adf(text)}})
    def create(self, summary, description, labels, fields, week, issuetype="Story", parent=None, priority="Medium"):
        f = {"project": {"key": self.project}, "issuetype": {"name": issuetype}, "summary": summary,
             "description": self._adf(description), "labels": labels, "priority": {"name": priority}}
        if parent: f["parent"] = {"key": parent}
        try: key = self._r("POST", "issue", json={"fields": f})["key"]
        except Exception:
            f.pop("priority", None)                      # some projects hide priority; file without it
            if issuetype == "Epic" and not getattr(self, "_epic_ok", True): f["issuetype"] = {"name": "Story"}
            key = self._r("POST", "issue", json={"fields": f})["key"]
        self._r("PUT", f"issue/{key}/properties/backloop", json={**fields, "created_week": week, "type": issuetype, "stage": "Proposed"})
        self._mine = getattr(self, "_mine", {}); self._mine[key] = list(labels)   # read-your-own-writes for search
        return key
    def set_priority(self, key, name):
        try: self._r("PUT", f"issue/{key}", json={"fields": {"priority": {"name": name}}})
        except Exception: pass
    def transition(self, key, to, week, by="roadmap-bot", note=""):
        name = self.MAP.get(to, to)
        t = [x for x in self._r("GET", f"issue/{key}/transitions")["transitions"] if x["to"]["name"].lower() == name.lower()]
        props = self.get_fields(key)
        if t: self._r("POST", f"issue/{key}/transitions", json={"transition": {"id": t[0]["id"]}})
        elif props.get("type") != "Epic":               # stories must follow the board; epics may have a simpler workflow
            raise ValueError(f"{key}: no transition to {name}; set RealJira.MAP to your workflow's names")
        self.set_fields(key, stage=to)                   # the decision is recorded even where Jira's workflow can't show it
        if note: self.comment(key, note, week)
    def comment(self, key, text, week):
        self._r("POST", f"issue/{key}/comment", json={"body": self._adf(f"*{when(week)}*\n{text}")})
    def status(self, key):
        stage = self.get_fields(key).get("stage")
        if stage: return stage
        name = self._r("GET", f"issue/{key}?fields=status")["fields"]["status"]["name"]
        return {v.lower(): k for k, v in self.MAP.items()}.get(name.lower(), name)
    def summary(self, key): return self._r("GET", f"issue/{key}?fields=summary")["fields"]["summary"]
    @staticmethod
    def _text(node):
        if node.get("type") == "text": return node.get("text", "")
        parts = [RealJira._text(c) for c in node.get("content", [])]
        sep = "\n" if node.get("type") in ("doc", "bulletList", "listItem") else ""
        return sep.join(parts)
    def comments(self, key):
        """Comments back as 'Week N (date): text', the same shape MockJira keeps."""
        out = []
        for c in self._r("GET", f"issue/{key}/comment?maxResults=100&orderBy=created")["comments"]:
            blocks = [self._text(b) for b in c["body"].get("content", [])]
            head = blocks[0] if blocks and blocks[0].startswith("Week ") else ""
            body = "\n".join(blocks[1:] if head else blocks)
            out.append(f"{head}: {body}" if head else body)
        return out
    def get_fields(self, key):
        try: return self._r("GET", f"issue/{key}/properties/backloop")["value"]
        except Exception: return {}
    def set_fields(self, key, **fields):
        cur = self._r("GET", f"issue/{key}/properties/backloop")["value"]; cur.update(fields)
        self._r("PUT", f"issue/{key}/properties/backloop", json=cur)
    def search(self, label="ai-proposed"):
        """JQL search is eventually consistent in Jira Cloud: a ticket created seconds ago may be missing.
        So results are merged with every ticket this run created itself (read-your-own-writes)."""
        out, start, inv = [], 0, {v: k for k, v in self.MAP.items()}
        def row(key, summary, labels, status):
            p = self.get_fields(key)
            return dict(key=key, summary=summary, labels=labels, status=p.get("stage") or inv.get(status, status), fields=p)
        while True:
            r = self._r("POST", "search/jql", json={"jql": f'project = "{self.project}" AND labels = "{label}" ORDER BY created',
                        "fields": ["summary", "status", "labels"], "maxResults": 100, **({"nextPageToken": start} if start else {})})
            for i in r["issues"]:
                out.append(row(i["key"], i["fields"]["summary"], i["fields"]["labels"], i["fields"]["status"]["name"]))
            start = r.get("nextPageToken")
            if not start: break
        seen = {o["key"] for o in out}
        for key, labels in getattr(self, "_mine", {}).items():
            if label in labels and key not in seen:
                f = self._r("GET", f"issue/{key}?fields=summary,status,labels")["fields"]
                out.append(row(key, f["summary"], f["labels"], f["status"]["name"]))
        return sorted(out, key=lambda o: int(o["key"].split("-")[1]))
