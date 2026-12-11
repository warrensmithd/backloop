"""The model's job, and only its job: write the ticket title, a short spec and a draft code change
from evidence that code has already gathered. It never sets the bucket, the money or the decision.
MODEL=mock (default, offline) or MODEL=claude (needs ANTHROPIC_API_KEY)."""
import os, json, re
PROTECTED = ("src/billing/", "src/pricing/", "src/auth/", "src/permissions/", "infra/secrets")

SCRIPTED = {
 "src/export/bulk.py": ("Chunked bulk export for large libraries",
    "Export in 500-sheet chunks with progress so Enterprise exports stop failing at step 3.",
    "- rows = export_all(library)\n+ for chunk in batched(library, 500):\n+     write_chunk(job, chunk)\n+     job.progress = chunk.index"),
 "src/suppliers/requests.py": ("Automated supplier chase emails",
    "Weekly reminders to suppliers with overdue sheets; flagged cases queue for compliance review.",
    "+ @weekly\n+ def chase_overdue():\n+     for req in overdue(days=14):\n+         queue_for_review(req) if req.flagged else send_reminder(req.supplier)"),
 "src/audit/log.py": ("Change history for every sheet", "Record who changed what on each sheet, and when.",
    "+ class SheetChange(Model):\n+     sheet_id, user, field, old, new, at"),
 "src/export/queue.py": ("Refactor export job queue", "Replace the 2-thread pool with a retrying job queue.",
    "- queue = ThreadPool(2)\n+ queue = JobQueue(retry=3, timeout=900)"),
 "src/ui/theme.ts": ("Theme switcher", "Add a light and dark theme toggle.", "+ export const themes = ['light', 'dark']"),
}

class MockModel:
    name = "offline mock"
    def draft(self, path, evidence, context="", bucket=""):
        if path in SCRIPTED: return dict(zip(("title", "spec", "diff"), SCRIPTED[path]))
        area = path.strip("/").split("/")[-1].replace("_", " ")
        return dict(title=f"Investigate {area}", spec=f"Evidence points at {area}; scope a fix.", diff="")

class ClaudeModel:
    name = "Claude"
    def __init__(self, model=None):
        import anthropic; self.c = anthropic.Anthropic(); self.m = model or os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5"); self.cache = {}
    def draft(self, path, evidence, context="", bucket=""):
        if path in self.cache: return self.cache[path]          # one draft per idea, not one per week
        self.cache[path] = d = self._draft(path, evidence, context, bucket)
        return d

    def _draft(self, path, evidence, context="", bucket=""):
        kind = (f"\nWork type, set by the roadmap rules and not yours to change: {bucket}. Title it as that kind of work: "
                "tech debt reads as internal engineering, metric only reads as a cosmetic tweak. "
                "Do not make it sound bigger than the evidence.") if bucket else ""
        prompt = (f"You are drafting a Jira story for Sheetwise, a safety data sheet library.\n"
                  f"Code area: {path}\nCurrent code:\n{context or '(not provided)'}\nEvidence:\n"
                  + "\n".join(f"- {e}" for e in evidence) + kind +
                  "\n\nReturn JSON only: {\"title\": short feature name as a PM would write it, "
                  "\"spec\": two sentences, \"diff\": a minimal unified diff for that file, under 40 lines}. "
                  "Do not estimate cost, value or priority.")
        try:
            r = self.c.messages.create(model=self.m, max_tokens=4000, messages=[{"role": "user", "content": prompt}])
            t = "".join(getattr(b, "text", "") for b in r.content if getattr(b, "type", "") == "text")
            mt = re.search(r"\{.*\}", t, re.S)
            if not mt: raise ValueError(f"no JSON in reply (stop reason: {r.stop_reason}); starts: {t[:80]!r}")
            d = json.loads(mt.group(0))
            if not all(isinstance(d.get(k), str) for k in ("title", "spec", "diff")): raise ValueError("missing fields")
            print(f"  drafted by {self.m}: {d['title']}")
            return d
        except Exception as e:                       # one bad reply should not stop a 12-week run
            print(f"  model draft failed for {path}: {type(e).__name__}: {str(e)[:160]}; using the scripted draft")
            return MockModel().draft(path, evidence, context)

def get_model():
    return ClaudeModel() if os.environ.get("MODEL") == "claude" else MockModel()

def guard(path, draft):
    """Code's job: block anything touching protected areas, and any diff aimed at another file."""
    if path.startswith(PROTECTED): return "blocked: protected area"
    for f in re.findall(r"^(?:\+\+\+|---) (?:[ab]/)?(\S+)", draft.get("diff", ""), re.M):
        if f != path and f != "/dev/null": return f"blocked: diff touches {f}"
    if not draft.get("title") or len(draft["title"]) > 80: return "blocked: bad title"
    return "ok"
