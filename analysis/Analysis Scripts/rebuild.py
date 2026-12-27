"""Rebuild with python -B rebuild.py (requires Matplotlib, no robot hardware)."""
from comparison import overall, position, stages
from patterns import failures_chart, blocks_chart, robustness
from summaries import *
from base64 import b64encode
import html


def build():
    # Fixed captions describe this verified dataset only.
    assert wins==[16,12] and carries==[16,19] and retained==[0,7]
    assert (both,u,v,neither)==(11,5,1,13)
    for draw in (overall,position,stages,failures_chart,blocks_chart,robustness):
        draw()
    labels=["Full task","Position","Stages","Failures","Wear","Sensitivity"]
    details=[
        ("Pairs","Each method had 30 trials. Of 30 matched pairs, 24 ended alike. Six split, five in favor of lateral. "
         "The data leave room for a smaller difference or a reversal in another session."),
        ("Rates","Center was 12/12 overall. Right was 0/12 and all 12 failed before release. "
         "Each 6/6 cell has a 95% Wilson interval of 61–100%. A 0/6 cell spans 0–39%. Those extremes are estimates."),
        ("Paired tests","Top-down made 19 carries and 12 clean drops. Lateral made 16 carries and 16 clean drops. "
         "On the 15 shared carries, the four differences all involved top-down retention. That subset excludes failed pickups."),
        ("Outcomes","V1 commanded 21.91 normalized units at release, versus 37.87 for lateral. The trials changed both "
         "approach and opening. Contact angle or wedging is plausible. The jaw sensor alone cannot identify the cause."),
        ("Retention","V1 Left went from three clean drops to three failures. Away had two failures in each half. "
         "Two failures predated the crack report. The same star was reused, with no unworn comparison object."),
        ("Sensitivity","T03, T15 and T51 were retried after distractions. The three counted retries all failed. Removing their "
         "matched pairs keeps the four-drop gap. Removing T37 and its partner also keeps it.")]
    buttons=[]
    panels=[]
    for i,(label,(table,note)) in enumerate(zip(labels,details),1):
        path,=PLOTS.glob(f"0{i}-*.png")
        img=b64encode(path.read_bytes()).decode("ascii")
        buttons.append(f'<button type="button" aria-controls="p{i}" aria-pressed="false">{i} &nbsp;{label}</button>')
        panels.append(f'<section id="p{i}"><img alt="{label}. {html.escape(note)}" src="data:image/png;base64,{img}">'
                      f'<aside><span>{html.escape(note)}</span><a href="Processed%20Data/{table.replace(" ","%20")}.csv">View data</a></aside></section>')
    template=(Path(__file__).parent/"viewer.html").read_text(encoding="utf-8")
    # The built viewer lives one level above this template.
    template = template.replace('href="../Methods.md"', 'href="Methods.md"')
    (ROOT/"Start.html").write_text(template.replace("<!--tabs-->","".join(buttons)).replace(
        "<!--pages-->","".join(panels)),encoding="utf-8")
    print(f"Verified {len(rows)} scores and {len(pairs)} pairs. Six figures saved.")
    print("McNemar",primary,"Block sign flip",block_p,"Position",position_p)


if __name__=="__main__":
    build()
