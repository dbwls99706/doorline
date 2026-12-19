"""Make the short README storyboard from the verified demo replay."""
import json
from PIL import Image, ImageDraw, ImageFont
from compare import ROOT, execute
from lab.render_replay import FONT_DIR

PAPER="#faf6ed"; INK="#182829"; MUTED="#51605d"; GREEN="#1d614e"; RED="#8f352b"
FONT=lambda variant,size: ImageFont.truetype(str(FONT_DIR/f"DejaVuSans{variant}.ttf"),size)
B=FONT("-Bold",39); SUB=FONT("",25); LABEL=FONT("-Bold",21); SMALL=FONT("",20)
W,H=900,440

def board(step, heading, line):
    im=Image.new("RGB",(W,H),PAPER)
    d=ImageDraw.Draw(im)
    d.text((36,30),f"DOORLINE   /   {step} OF 3",font=LABEL,fill=GREEN)
    d.text((36,76),heading,font=B,fill=INK)
    d.text((37,135),line,font=SUB,fill=MUTED)
    d.line((36,184,864,184),fill="#d8d0bf",width=2)
    d.text((38,405),"Software replay · command acceptance, not physical motion",font=SMALL,fill=MUTED)
    return im,d

def card(d,x,title,value,line,tone):
    bg={"neutral":"#ece8de","red":"#f6dfd7","green":"#deebe0"}[tone]
    col={"neutral":INK,"red":RED,"green":GREEN}[tone]
    d.rounded_rectangle((x,211,x+397,379),radius=16,fill=bg)
    d.text((x+22,229),title,font=LABEL,fill=MUTED)
    d.text((x+22,267),value,font=B,fill=col)
    d.text((x+22,332),line,font=SMALL,fill=INK)

def main():
    profile=ROOT/"candidate/profiles/demo.json"
    fixture=ROOT/"candidate/fixtures/demo-reapproval.jsonl"
    events=[json.loads(line) for line in fixture.read_text(encoding="utf-8").splitlines() if line]
    before,after=[execute(engine,profile,events) for engine in ("baseline","candidate")]
    second=next(i for i,e in enumerate(events[1:],1)
                if e.get("sample",{}).get("clear") is False)
    stale=next(i for i,e in enumerate(events) if "ack" in e and i>second)
    old_start=next(i for i,e in enumerate(events) if "start" in e and i>stale)
    new_ack=next(i for i,e in enumerate(events) if "ack" in e and i>old_start)
    new_start=next(i for i,e in enumerate(events) if "start" in e and i>new_ack)
    assert not before[second]["motor_active"] and not after[second]["motor_active"]
    assert before[old_start]["start_calls"]==1 and after[old_start]["start_calls"]==0
    assert after[new_ack]["start_calls"]==0 and after[new_ack]["decision"]["state"]=="ready"
    assert after[new_start]["start_calls"]==1 and after[new_start]["motor_active"]

    im1,d=board(1,"The doorway is blocked again.","An approval from the first clearance is still in transit.")
    card(d,36,"EARLIER GATE","Same incident","The first approval can still count.","neutral")
    card(d,467,"DOORLINE","Approval void","A new clearance needs new approval.","green")

    im2,d=board(2,"The old approval arrives.","Both gates get the same request to start.")
    card(d,36,"EARLIER GATE","Starts","The delayed approval was accepted.","red")
    card(d,467,"DOORLINE","Waits","The delayed approval was rejected.","green")

    im3,d=board(3,"New approval. Then Start.","Approval alone does not move the robot.")
    card(d,36,"DOORLINE · NEW APPROVAL","Ready","No Start command has passed.","neutral")
    card(d,467,"DOORLINE · NEW START","Starts","One Start command passes.","green")

    assets=ROOT/"assets"
    im2.save(assets/"replay-at-a-glance.png",optimize=True)
    im1.save(assets/"doorline-quick-replay.gif",save_all=True,append_images=[im2,im3],
             duration=[3300,4500,3900],loop=0,optimize=True)

if __name__=="__main__":
    main()
