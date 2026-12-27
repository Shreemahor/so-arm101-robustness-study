"""Main task, location and stage comparison."""
from canvas import *
from summaries import *


def overall():
    f=Page(1,"Full task","Lateral completed four more drops",
           "One success required an unassisted lift, carry and release beyond the table edge.")
    t=f.text
    t(52,214,"Completed tasks",21,ink,True)
    t(1148,214,"95% Wilson interval",17,gray,False,"right")
    for j in range(6):
        x=315+114*j
        f.line(x,251,x,406)
        t(x,428,f"{20*j}%",16,gray,False,"center")
    for i,(label,w,c) in enumerate(zip(["V0-R2  Lateral","V1  Top-down"],wins,colors)):
        lo,hi=wilson(w,30)
        y=285+91*i
        t(52,y-12,label,22,c,True)
        t(52,y+16,f"{w} of 30 trials",18,gray)
        f.line(315+570*lo,y,315+570*hi,y,c,6)
        f.dot(315+570*w/30,y,c,12)
        t(1148,y-11,f"{w/30:.1%}",28,c,True,"right")
        t(1148,y+19,f"{lo:.1%} to {hi:.1%}",17,gray,False,"right")
    f.box(52,466,1096,2,edge)
    t(52,502,"30 pairs matched by position and block",21,ink,True)
    x=52
    for count,c,label in zip((both,u,v,neither),("#2B495B",mint,blue,"#D5E0E6"),
                             ("Both succeeded","Only lateral","Only top-down","Neither succeeded")):
        for j in range(count):
            f.box(x,532,32,39,c)
            x+=36.7
    for i,(label,count,c) in enumerate(zip(("Both succeeded","Only lateral","Only top-down","Neither succeeded"),
                                           (both,u,v,neither),(ink,mint,blue,gray))):
        t(52+274*i,612,f"{count}   {label}",19,c,True)
    f.save("Full-task","Only six pairs split. Lateral won five of those six.",
           f"Exact paired McNemar p = {primary:.3f}. The observed lead of {(wins[0]-wins[1])/30*100:.1f} points is uncertain in this small study.")


def position():
    f=Page(2,"Position map","Both paths went from 6/6 at center to 0/6 at right",
           "Each square shows complete drops out of six attempts. The four outer marks are 10 mm from center.")
    t=f.text
    palette=["#E3EAF0","#C6E3DE","#97D2C5","#52AD9E","#30897F","#106E68","#035A56"]
    coords=dict(Center=(0,0),Left=(-1,0),Right=(1,0),Away=(0,-1),Toward=(0,1))
    for i,(m,g) in enumerate(zip(METHODS,groups)):
        cx=317+560*i
        t(cx,218,["V0-R2  /  Lateral","V1  /  Top-down"][i],24,colors[i],True,"center")
        for p,(dx,dy) in coords.items():
            k=sum(map(win,select(g,position=p)))
            x,y=cx+160*dx,435+125*dy
            c=white if k>=4 else ink
            f.box(x-76,y-58,152,116,palette[k])
            t(x,y-24,p,19,c,True,"center")
            t(x,y+16,f"{k}/6",33,c,True,"center")
    f.line(598,209,598,621)
    f.save("Position","Away means toward the wall. Toward means toward the operator.",
           f"Exact position test across five marks, p = {position_p:.5f}. Six attempts per cell leave wide uncertainty.")


def stages():
    f=Page(3,"Task stages","Top-down made more carries but missed seven drops",
           "Each bar starts with 30 trials. A carry means the star reached the drop point, even if it stayed caught.")
    t=f.text
    for i,(y,n,w,c) in enumerate(zip([258,388],carries,wins,colors)):
        t(52,y-34,METHODS[i],23,c,True)
        t(1148,y-34,f"{n}/30 carried   ·   {w}/{n} released after carry",19,ink,True,"right")
        x=52
        for k,shade,textcol in ((w,c,white),(n-w,rust,white),(30-n,edge,ink)):
            if k:
                width=k*1096/30
                f.box(x,y,width,66,shade)
                t(x+width/2,y+33,str(k),25,textcol,True,"center")
                x+=width
    for x,c,name in ((52,mint,"Lateral success"),(309,blue,"Top-down success"),(590,rust,"Failed release"),(850,edge,"Lost before drop point")):
        f.box(x,492,17,17,c)
        t(x+26,501,name,18)
    f.box(52,549,1096,2,edge)
    t(52,587,"When both reached the drop point",21,ink,True)
    t(52,623,f"In those {len(shared)} pairs, lateral released 15/15 and top-down 11/15. This comparison is exploratory.",19,gray)
    f.save("Stages","Recovering four of the seven missed releases would tie lateral at 16/30.",
           "Recovering five would put top-down ahead, assuming every other result stayed the same. No fix was tested.")
