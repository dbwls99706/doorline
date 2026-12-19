"""Offline replay. Each decision is evaluated by an independently clocked emulated sink."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
if __package__:
    from .doorline import Gate, SimulatedBase
    from .profile import Profile, read_json, uint
else:
    from doorline import Gate, SimulatedBase
    from profile import Profile, read_json, uint

def run(events, profile, session):
    g,base=Gate(profile,session),SimulatedBase(profile,session)
    for index,e in enumerate(events,1):
        if type(e) is dict and set(e)=={"poll_ms"}:
            t=e["poll_ms"]
            active=base.moving(t)
            yield {"row":index,"poll_ms":t,"motor_active":active,"start_calls":base.start_calls}
        else:
            d=g.step(e)
            base.accept(d,d.now_ms)
            yield {"row":index,"decision":asdict(d),"motor_active":base.moving(d.now_ms),
                   "start_calls":base.start_calls}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profile",type=Path,required=True)
    p.add_argument("--session",type=int,required=True,help="trusted boot epoch from fixture or epoch.py")
    p.add_argument("--events",type=Path,required=True)
    a=p.parse_args(argv)
    try:
        profile=Profile.load(a.profile)
        if not uint(a.session,positive=True): raise ValueError("invalid boot epoch")
        # A syntactically invalid input file is rejected as a whole; no prefix is committed.
        events=[read_json(line) for line in a.events.read_text(encoding="utf-8").splitlines() if line.strip()]
        if not events: raise ValueError("empty trace")
        for row in run(events,profile,a.session):
            print(json.dumps(row,sort_keys=True,separators=(",",":")))
    except (ValueError,OSError,RecursionError) as exc:
        print("replay refused: "+str(exc),file=sys.stderr)
        return 2
    return 0

if __name__=="__main__": raise SystemExit(main())
