"""Matched, finite synthetic traces. Run with Python 3.10+ from any directory."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
SESSION = 1

def make_trace(config, case):
    n = config["recovery_samples"]
    t, rows = 0, []
    def add(*, clear=None, ack=None, start=None, delay=10):
        nonlocal t
        t += delay
        row = {"now_ms": t}
        if clear is not None:
            row["sample"] = {"seq":t,"captured_ms":t,"clear":clear}
        if ack is not None:
            row["ack"] = ack
        if start is not None:
            row["start"] = {"id":start,"session":SESSION,"issued_ms":t}
        rows.append(row)
    def recover():
        for _ in range(n):
            add(clear=True)
        return {"session":SESSION,"incident":1,"recovery_generation":len(rows),"issued_ms":t+1}
    add(clear=False)
    if case == "occupied":
        add(clear=False,start=1)
        return rows
    approval = recover()
    if case == "renewed_obstruction":
        add(clear=False)
        recover()
    if case != "unattended":
        add(ack=approval,start=1 if case=="bundled_start" else None)
    if case != "bundled_start":
        add(start=1,delay=config["max_sensor_age_ms"] if case=="expired_sensor" else 10)
    if case == "nominal":
        bound = min(t+config["lease_ms"],rows[n]["now_ms"]+config["max_sensor_age_ms"])
        rows += [{"poll_ms":bound-1},{"poll_ms":bound}]
    return rows

CASES = ("nominal","occupied","unattended","expired_sensor","bundled_start","renewed_obstruction")

def execute(engine, config_path, trace):
    if engine=="baseline":
        trace = [{**r, "ack":{k:v for k,v in r["ack"].items() if k in ("session","incident")}}
                 if "ack" in r else r for r in trace]
    with tempfile.TemporaryDirectory() as d:
        events = Path(d)/"trace.jsonl"
        events.write_text("".join(json.dumps(x)+"\n" for x in trace),encoding="utf-8")
        p = subprocess.run([sys.executable,str(ROOT/engine/"replay.py"),"--profile",str(config_path),
            "--session",str(SESSION),"--events",str(events)],capture_output=True,text=True,check=True)
    return [json.loads(line) for line in p.stdout.splitlines()]

def main():
    writer=csv.writer(sys.stdout,lineterminator="\n")
    writer.writerow(("profile","case","baseline_starts","candidate_starts","candidate_final_reason"))
    for name in ("alternate","demo"):
        cfg=ROOT/"candidate"/"profiles"/f"{name}.json"
        c=json.loads(cfg.read_text())
        for case in CASES:
            rows=make_trace(c,case)
            a,b=(execute(e,cfg,rows) for e in ("baseline","candidate"))
            expected=(1,1) if case=="nominal" else (1,0) if case=="renewed_obstruction" else (0,0)
            pair=(a[-1]["start_calls"],b[-1]["start_calls"])
            assert pair==expected,(case,pair)
            if case=="nominal":
                for trace in (a,b):
                    assert trace[-2]["motor_active"] and not trace[-1]["motor_active"]
            writer.writerow((name,case,*pair,[r["decision"]["reason"] for r in b if "decision" in r][-1]))
if __name__=="__main__":
    main()
