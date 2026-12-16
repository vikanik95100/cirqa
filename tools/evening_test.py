import copy, json, time
from pipeline import crypto, evening, run
from pipeline.model import build_app
days = sorted(run.load_history().values(), key=lambda d: d["date"])
out = {}
for n in (len(days), len(days) - 1, len(days) - 2):
    d = copy.deepcopy(days[:n]); a = build_app(d, "")
    out[a["date"]] = evening.write(a, d); time.sleep(20)
(run.STATE / "evening_test.enc").write_text(crypto.seal(crypto.state_key(), json.dumps(out).encode()))
print("done", [bool(v) for v in out.values()])
