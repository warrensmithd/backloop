"""Build web/cost.html from measured model usage and the run export.
    python3 make_cost.py                        # uses data/live/usage.json and data/live/export.json"""
import json, sys
from pathlib import Path
HERE = Path(__file__).parent
u = json.loads((HERE / "data/live/usage.json").read_text())["calls"]
ex = json.loads((HERE / "data/live/export.json").read_text())
meas = {"calls": len(u), "in": sum(c["input_tokens"] for c in u), "out": sum(c["output_tokens"] for c in u),
        "repeats": ex.get("summary", {}).get("repeats_stopped", 0)}
html = (HERE / "web/cost_template.html").read_text().replace("__MEAS__", json.dumps(meas))
(HERE / "web/cost.html").write_text(html)
print("Wrote web/cost.html", meas)
