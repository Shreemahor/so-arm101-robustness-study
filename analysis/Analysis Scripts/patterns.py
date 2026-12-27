"""Failure labels, gripper behavior and order effects."""
from canvas import *
from summaries import *


def failures_chart():
    f=Page(4,"Failure modes","Every failed release came from two top-down marks",
           "The operator assigned one outcome per trial. A push and a slip could occur in the same movement.")
    t=f.text
    t(52,216,"Failure label",19,gray,True)
    for i,m in enumerate(METHODS):
        t(350+422*i,216,m,20,colors[i],True)
    for k,(code,label) in enumerate([("push","Pushed"),("slip","Slipped"),("release_failure","Failed release")]):
        y=269+k*56
        t(52,y,label,20,ink,True)
        for i,g in enumerate(groups):
            x=350+422*i
            n=len(select(g,outcome=code))
            for j in range(10):
                f.box(x+j*29,y-13,24,26,colors[i] if j<n else fog)
            t(x+313,y,n,21,colors[i],True)
    t(52,437,"Each filled square represents one failure. Total failures were 14 lateral and 18 top-down.",18,gray)
    f.line(52,473,1148,473)
    t(52,510,"Top-down release opening",22,ink,True)
    t(1148,510,"Peak reading   /   higher means more open",17,gray,False,"right")
    for i,(label,fn,c) in enumerate([("Clean drops",win,blue),("Star retained",stuck,rust)]):
        z=[float(r["peak"]) for r in groups[1] if fn(r)]
        y=557+54*i
        t(52,y,f"{label}  ·  {len(z)}",19,c,True)
        f.box(353,y-3,480,6,edge)
        f.line(353+(min(z)-21.3)*740,y,353+(max(z)-21.3)*740,y,c,5)
        for value in set(z):
            f.dot(353+(value-21.3)*740,y,c,8)
        t(1148,y,f"{min(z):.2f} – {max(z):.2f}" if max(z)!=min(z) else f"{min(z):.2f}",20,c,True,"right")
    f.save("Failures","The gripper reached at least as much opening on failed drops as on clean drops.",
           "Four failures were Away and three Left. Opening alone cannot show whether a point caught on one finger.")


def blocks_chart():
    f=Page(5,"Sequence and wear","Left changed after halfway. Away did not.",
           "Top-down reached the drop point on all 12 Left and Away trials. Each square below is one carry.")
    t=f.text
    t(52,220,"Block",19,gray,True)
    for i in BLOCKS:
        x=280+145*(i-1)
        t(x+61,220,str(i),20,ink,True,"center")
        for j,p in enumerate(("Left","Away")):
            r,=select(groups[1],block=i,position=p)
            y=247+j*74
            f.box(x,y,122,62,rust if stuck(r) else mint)
            t(x+61,y+19,r["trial"],16,white,False,"center")
            t(x+61,y+42,"Held" if stuck(r) else "Dropped",16,white,True,"center")
    t(52,278,"Left",20,ink,True)
    t(52,352,"Away",20,ink,True)
    f.line(703,199,703,390,ink,2)
    t(52,426,"All marks",19,gray,True)
    for j,(label,vals) in enumerate((("Lateral success",totals[0]),("Top-down success",totals[1]),
                                     ("Top-down held",[sum(map(stuck,select(groups[1],block=i))) for i in BLOCKS]))):
        y=470+40*j
        t(52,y,label,18,[mint,blue,rust][j],True)
        for k,x in enumerate(vals):
            t(341+145*k,y,f"{x}/5",19,ink,False,"center")
    t(52,617,"Among all top-down carries, retention rose from 2/9 to 5/10. The crack was first reported after T30.",19,gray)
    f.save("Blocks","Wear remains a hypothesis. The crack’s onset and contact point were never measured.",
           f"Exploratory first-half versus second-half Fisher test, p = {wear[0]['two_sided_fisher_p']:.3f}. One star was reused throughout.")


def robustness():
    f=Page(6,"Sensitivity","The lead persisted when we removed each block",
           "The scale shows the lateral success rate minus the top-down success rate in percentage points.")
    t=f.text
    for i in range(5):
        x=402+143*i
        f.line(x,225,x,568)
        t(x,205,f"{5*i}",16,gray,False,"center")
    for i,r in enumerate(sensitivity):
        y=248+i*38
        c=ink if i==0 else mint
        x=402+28.6*r["gap_points"]
        t(52,y,r["scenario"],18,c,i==0)
        f.line(402,y,x,y,c,4)
        f.dot(x,y,c,7)
        t(1148,y,f"+{r['gap_points']:.1f}",19,c,True,"right")
    t(52,603,"The three distracted attempts were retried. Even assigning each first attempt a success or a failure",18,gray)
    t(52,631,"in whichever way favors one path most leaves the lateral lead between 6.7 and 16.7 points.",18,gray)
    f.save("Sensitivity","The direction is consistent. The size of the advantage is still uncertain.",
           f"Swapping entire blocks as a dependence check gives p = {block_p:.3f}. Six blocks came from one setup.")
