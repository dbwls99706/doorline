"""Render the incident-only and Doorline consumers from the same replay.
Requires Pillow. All timings, statuses and Start counts are replay data.
The glyphs indicate virtual command activity, not robot dynamics.
"""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from compare import ROOT, execute

FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")

EVENT_TEXT = {
    "start": "A separate Start request arrives",
    "first": "The first clear window opens",
    "occupied": "The doorway is occupied again",
    "new": "The second clear window opens",
    "approval": "An operator acknowledgement arrives",
    "timeout": "The virtual lease reaches its deadline",
    "sample": "The sensor publishes a clear sample",
}
REASON_TEXT = {
    "operator_required":"WAITING FOR OPERATOR",
    "acknowledged_new_start_required":"ARMED · NO START",
    "start_permitted":"START ACCEPTED",
    "absent_invalid_or_occupied":"INTERLOCKED",
    "command_lease_expired":"LEASE EXPIRED",
    "sensor_expired":"SENSOR EXPIRED",
}

def scenes(events, baseline, proposed):
    state = None
    first = None
    for i,(event,a,b) in enumerate(zip(events,baseline,proposed,strict=True)):
        if "sample" in event:
            state=event["sample"]["clear"]
        ms=event.get("now_ms",event.get("poll_ms"))
        gen=b.get("decision",{}).get("recovery_generation")
        if gen is not None and gen!=first:
            key="first" if first is None else "new"
            first=gen
        elif "poll_ms" in event:
            key="timeout"
        elif "start" in event:
            key="start"
        elif "ack" in event:
            key="approval"
        elif state is False:
            key="occupied"
        else:
            key="sample"
        label=EVENT_TEXT[key]
        if i==0 and state is False:
            label="The doorway is occupied"
        if "ack" in event:
            n=event["ack"]["recovery_generation"]
            if b["decision"]["reason"]=="operator_required":
                label=f"Old approval for recovery {n} arrives"
            elif b["decision"]["reason"]=="acknowledged_new_start_required":
                label=f"Current approval for recovery {n} arrives"
        yield dict(time=ms,label=label,clear=state,rows=(a,b),
                   hold=1650 if key in ("start","approval","timeout") else 900 if key in ("first","new","occupied") else 380)

def frame(s,fonts,phase):
    W,H=940,536
    im=Image.new("RGB",(W,H),"#122027"); d=ImageDraw.Draw(im)
    title,bold,body,mono,tiny=fonts
    def text(x,y,t,font=body,fill="#edf4f5"):
        d.text((x,y),str(t),font=font,fill=fill)
    text(34,24,"DOORLINE",title)
    text(34,72,"Replay of a delayed restart approval",body,"#a8c3c4")
    d.rounded_rectangle((736,28,904,76),radius=10,fill="#253a42")
    text(750,41,f"{s['time']:>4} ms virtual",tiny,"#c6dbde")
    d.line((34,112,906,112),fill="#46606a")
    text(34,132,s["label"],bold)
    door_color="#58c6a4" if s["clear"] else "#ff9e75"
    text(34,174,"Sensor: " + ("clear" if s["clear"] else "occupied"),tiny,door_color)
    for i,(row,left,identifier) in enumerate(zip(s["rows"],(34,486),("Incident-only gate","Doorline"),strict=True)):
        right=left+420
        active=row["motor_active"]
        reason=row.get("decision",{}).get("reason")
        status=REASON_TEXT.get(reason,"VIRTUAL LEASE ENDED" if not active else "LEASE ACTIVE")
        color=("#ffb193" if i==0 else "#8fe0c3") if active else "#bdcdd5"
        d.rounded_rectangle((left,214,right,482),radius=14,fill="#192c35",outline="#38535d",width=2)
        text(left+20,231,identifier,bold)
        text(left+20,275,status,mono,color)
        d.rounded_rectangle((left+20,324,right-20,408),radius=9,fill="#102129")
        gate=left+310
        d.line((gate,331,gate,401),fill=door_color,width=5 if not s["clear"] else 2)
        if not s["clear"]:
            d.rounded_rectangle((gate-10,349,gate+10,381),radius=3,fill=door_color)
        # Move the command-activity icon only while the actual simulated sink is active.
        x=left+95+round(80*phase) if active else left+95
        if active:
            for z in (36,49,62):
                d.line((x-z,365,x-z+13,365),fill=color,width=3)
        d.rounded_rectangle((x-23,346,x+23,384),radius=10,outline=color,width=3)
        d.ellipse((x+8,360,x+16,368),fill=color)
        text(left+20,434,f"Accepted Starts: {row['start_calls']}",mono,color)
    text(34,505,"Glyphs indicate virtual command activity; no physics or real-device capture.",tiny,"#a8c3c4")
    return im

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profile",type=Path,default=ROOT/"candidate/profiles/demo.json")
    p.add_argument("--events",type=Path,default=ROOT/"candidate/fixtures/demo-reapproval.jsonl")
    p.add_argument("--output",type=Path,default=ROOT/"assets/doorline-replay.gif")
    p.add_argument("--font-dir",type=Path,default=FONT_DIR)
    args=p.parse_args()
    events=[json.loads(l) for l in args.events.read_text(encoding="utf8").splitlines() if l.strip()]
    before,after=[execute(n,args.profile,events) for n in ("baseline","candidate")]
    fonts=[ImageFont.truetype(str(args.font_dir/p),n) for p,n in [
        ("DejaVuSans-Bold.ttf",34),("DejaVuSans-Bold.ttf",23),("DejaVuSans.ttf",22),
        ("DejaVuSansMono.ttf",17),("DejaVuSans.ttf",16)]]
    frames,durations=[],[]
    for s in scenes(events,before,after):
        n=6 if any(r["motor_active"] for r in s["rows"]) else 1
        frames.extend(frame(s,fonts,i/max(1,n-1)) for i in range(n))
        durations.extend([s["hold"]//n]*n)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    frames[0].save(args.output,save_all=True,append_images=frames[1:],duration=durations,loop=0,optimize=True,disposal=1)

if __name__=="__main__":
    main()
