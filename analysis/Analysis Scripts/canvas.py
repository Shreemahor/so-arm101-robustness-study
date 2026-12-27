"""Shared drawing primitives. Each plate is a single landscape page."""
from pathlib import Path
import os
import tempfile
os.environ.setdefault("MPLCONFIGDIR",str(Path(tempfile.gettempdir())/"so101-mpl"))
import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib import font_manager
from study import PLOTS

ink="#152E40"
gray="#455E70"
edge="#D7E1E6"
mint="#08756D"
blue="#3658A1"
rust="#B44620"
fog="#EFF4F6"
light="#E3F3EF"
white="#FFFFFF"
colors=[mint,blue]
matplotlib.rcParams["font.family"]="DejaVu Sans"


class Page:
    def __init__(self,n,label,title,sub):
        self.n=n
        self.fig=Figure(figsize=(12,8),dpi=150,facecolor=white)
        FigureCanvasAgg(self.fig)
        self.ax=self.fig.add_axes([0,0,1,1],xlim=(0,1200),ylim=(800,0))
        self.ax.set_axis_off()
        self.words=[]
        self.box(0,0,1200,9,mint)
        self.text(52,47,"SO-ARM101    /    POSITION STUDY                                      "+label.upper(),17,mint,True)
        self.text(1148,47,f"0{n}   /   06",17,gray,True,"right")
        self.text(50,98,title,36,ink,True)
        self.text(52,145,sub,20,gray)
        self.box(52,177,1096,2,edge)
    def text(self,x,y,txt,sz=19,col=ink,bold=False,align="left",span=None):
        a=self.ax.text(x,y,str(txt),ha=align,va="center",fontsize=sz*.72,color=col,
                       weight="bold" if bold else "normal",zorder=6)
        self.words.append((a,span))
    def box(self,x,y,w,h,c):
        self.ax.add_patch(Rectangle((x,y),w,h,linewidth=0,facecolor=c))
    def line(self,x,y,u,v,c=edge,w=2):
        self.ax.plot([x,u],[y,v],color=c,lw=w*.72,solid_capstyle="round")
    def dot(self,x,y,c,r=8):
        self.ax.plot(x,y,"o",color=c,markersize=r*1.44,markeredgecolor=white,
                     markeredgewidth=1.2,zorder=4)
    def save(self,name,lead,note):
        self.box(52,666,1096,100,fog)
        self.box(52,666,6,100,mint)
        self.text(78,697,lead,21,ink,True,span=1048)
        self.text(78,735,note,18,gray,span=1048)
        self.fig.canvas.draw()
        for t,span in self.words:
            rect=t.get_window_extent()
            assert rect.x0>=0 and rect.x1<=1800 and rect.y0>=0 and rect.y1<=1200,t.get_text()
            if span and rect.width>span*1.5:
                raise ValueError((t.get_text(),rect.width/1.5,span))
        self.fig.savefig(PLOTS / f"0{self.n}-{name}.png")
        self.fig.clear()
