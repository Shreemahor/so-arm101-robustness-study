"""Produce compact tables with explicit denominators. Measurements are from the frozen audit."""
from study import *
from exact import fisher, matched, signflip, spatial, wilson


def estimate(method, mark, event, num, den):
    lo, hi = wilson(num,den)
    return dict(method=method, position=mark, event=event, count=num, total=den,
                percent=round(100*num/den,1), low_95_pct=round(100*lo,1), high_95_pct=round(100*hi,1))


rates, blocks, failures, comparisons = [], [], [], []
for m, g, w, c in zip(METHODS, groups, wins, carries):
    for name,x,n in (("complete",w,30),("carried",c,30),("released given carry",w,c)):
        rates.append(estimate(m, "All",name,x,n))
    for p in PLACES:
        part=select(g,position=p)
        rates.append(estimate(m,p,"complete",sum(map(win,part)),len(part)))
        failures.append(dict(method=m,position=p,**{k:len(select(part,outcome=k)) for k in OUTCOMES}))
    for i in BLOCKS:
        part=select(g,block=i)
        blocks.append(dict(block=i,method=m,attempts=len(part),carried=sum(map(carried,part)),
                           retained=sum(map(stuck,part)),success=sum(map(win,part))))
write("Rates.csv",rates)
write("Outcomes.csv",failures)
write("Blocks.csv",blocks)
write("Pairs.csv",[dict(pair=a["pair"],block=a["block"],position=a["position"],
                        lateral=a["trial"],top_down=b["trial"],lateral_result=a["outcome"],
                        top_down_result=b["outcome"],both_carried=carried(a) and carried(b),
                        lateral_minus_top=int(win(a))-int(win(b))) for a,b in pairs])
shared=[(a,b) for a,b in pairs if carried(a) and carried(b)]
for name, subset, fn in (("Complete task",pairs,win),("Carried to drop",pairs,carried),
                         ("Failed release per attempt",pairs,stuck),("Released when both carried",shared,win)):
    both, u, v, neither, p=matched(subset,fn)
    comparisons.append(dict(event=name,pairs=len(subset),both=both,lateral_only=u,top_only=v,
                            neither=neither,exact_mcnemar_p=p))
write("Paired tests.csv",comparisons)
both, u, v, neither, primary=matched(pairs,win)
grid=[[sum(map(win,select(rows,block=i,position=p))) for p in PLACES] for i in BLOCKS]
position_p=spatial(grid)
totals=[[sum(map(win,select(g,block=i))) for i in BLOCKS] for g in groups]
block_p=signflip([a-b for a,b in zip(*totals)])
wear=[]
for pos in (PLACES, ("Left","Away"), ("Left",), ("Away",)):
    subset=[r for r in groups[1] if r["position"] in pos and carried(r)]
    early=[r for r in subset if int(r["block"])<=3]
    late=[r for r in subset if int(r["block"])>3]
    a,n,b,m=sum(map(stuck,early)),len(early),sum(map(stuck,late)),len(late)
    wear.append(dict(marks="All" if pos==PLACES else " + ".join(pos),early_fail=a,early_carry=n,
                     late_fail=b,late_carry=m,two_sided_fisher_p=round(fisher(a,n,b,m),6)))
write("Retention.csv",wear)
omitted={r["pair"] for r in raw if r["scored"]=="no"}
sensitivity=[]
for label,exclude in [("Scored",set()),("Remove pairs with a retry",omitted),
                      ("Remove pair with T37",{"P19"})]+[(f"Remove block {i}",{r["pair"] for r in select(rows,block=i)}) for i in BLOCKS]:
    sample=[(a,b) for a,b in pairs if a["pair"] not in exclude]
    a,x,y,d,p=matched(sample,win)
    sensitivity.append(dict(scenario=label,pairs=len(sample),lateral=a+x,top_down=a+y,
                            gap_points=round((x-y)*100/len(sample),1),p=round(p,6)))
write("Sensitivity.csv",sensitivity)
