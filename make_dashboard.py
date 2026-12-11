"""Build web/dashboard.html from data/export.json (the board read back from Jira, or the offline run).
    python3 run_live.py export && python3 make_dashboard.py     # from your Jira
    python3 make_dashboard.py --offline                          # from a fresh offline run
    python3 make_dashboard.py data/live/export.json              # from a saved export"""
import json, sys
from pathlib import Path
HERE = Path(__file__).parent
src = Path(next((a for a in sys.argv[1:] if a.endswith(".json")), HERE / "data" / "export.json"))
if "--offline" in sys.argv or not src.exists():
    import engine
    s, r, J, log = engine.run(True); engine.run_platform(J, log, True)
    src.write_text(json.dumps(engine.export(J, engine.summarize(log)), indent=1))
data = json.loads(src.read_text())
html = (HERE / "web" / "dashboard_template.html").read_text().replace("__DATA__", json.dumps(data).replace("</", "<\\/"))
(HERE / "web" / "dashboard.html").write_text(html)
print(f"Wrote web/dashboard.html from {len(data['tickets'])} tickets")
