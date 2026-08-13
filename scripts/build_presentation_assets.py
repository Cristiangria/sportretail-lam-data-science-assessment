"""Build a static dashboard preview and the executive one-page PDF."""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "processed" / "orders_enriched.parquet"
PDF = ROOT / "outputs" / "pdf" / "business_one_pager.pdf"
PREVIEW = ROOT / "tmp" / "pdfs" / "dashboard_preview.png"

INK = "#171717"; MUTED = "#687076"; ACCENT = "#2F6B5F"; GOLD = "#D9A441"
RISK = "#B5523B"; PAPER = "#FBFAF7"; LINE = "#E4E1DA"


def money(value):
    return f"${value/1_000_000:.2f}M" if value >= 1_000_000 else f"${value/1_000:.0f}K"


def wrap(c, text, x, y, width, font="Helvetica", size=9, leading=12, color=INK):
    words = text.split(); lines=[]; current=""
    for word in words:
        test = f"{current} {word}".strip()
        if stringWidth(test, font, size) <= width: current=test
        else: lines.append(current); current=word
    if current: lines.append(current)
    c.setFont(font,size); c.setFillColor(colors.HexColor(color))
    for line in lines:
        c.drawString(x,y,line); y-=leading
    return y


def build_preview(df):
    valid=df[df.revenue_usable_flag].copy(); delivered=valid[valid.order_status.eq("delivered")]
    fig=plt.figure(figsize=(16,10),facecolor=PAPER); gs=fig.add_gridspec(3,2,height_ratios=[.45,1,1],hspace=.45,wspace=.28)
    ax0=fig.add_subplot(gs[0,:]); ax0.axis("off")
    metrics=[("DELIVERED",delivered.revenue.sum(),ACCENT),("OPEN PIPELINE",valid.loc[valid.order_status.isin(['confirmed','shipped']),'revenue'].sum(),GOLD),("CANCELLED",valid.loc[valid.order_status.eq('cancelled'),'revenue'].sum(),RISK),("GROSS",valid.revenue.sum(),INK)]
    for i,(label,val,color) in enumerate(metrics):
        ax0.text(.02+i*.245,.66,label,transform=ax0.transAxes,color=MUTED,fontsize=9,fontweight="bold")
        ax0.text(.02+i*.245,.16,money(val),transform=ax0.transAxes,color=color,fontsize=25,fontweight="bold")
    ax0.text(.02,1.12,"Wholesale performance, from demand to delivery",transform=ax0.transAxes,fontsize=24,fontweight="bold",color=INK)
    monthly=valid.assign(month=valid.order_date.dt.month).pivot_table(index="month",columns="order_status",values="revenue",aggfunc="sum",fill_value=0)
    monthly[[c for c in ['delivered','shipped','confirmed','cancelled'] if c in monthly]].plot(kind="bar",stacked=True,ax=fig.add_subplot(gs[1,0]),color=[ACCENT,"#719A90",GOLD,RISK],width=.75)
    ax=fig.axes[-1]; ax.set_title("Monthly value flow by status",loc="left",fontweight="bold"); ax.set_xlabel("Month"); ax.set_ylabel("Order value (USD)"); ax.legend(frameon=False,fontsize=8)
    mix=delivered.groupby("category").revenue.sum().sort_values(); ax=fig.add_subplot(gs[1,1]); ax.barh(mix.index,mix.values,color=ACCENT); ax.set_title("Delivered value by category",loc="left",fontweight="bold"); ax.set_xlabel("USD")
    cc=delivered.groupby("country").revenue.sum().sort_values(); ax=fig.add_subplot(gs[2,0]); ax.barh(cc.index,cc.values,color="#628478"); ax.set_title("Delivered value by market",loc="left",fontweight="bold"); ax.set_xlabel("USD")
    market=valid.groupby("country").revenue.sum(); can=valid[valid.order_status.eq("cancelled")].groupby("country").revenue.sum(); rate=(can/market).fillna(0).sort_values(); ax=fig.add_subplot(gs[2,1]); ax.barh(rate.index,rate.values,color=[RISK if x>=.17 else GOLD if x>=.1 else ACCENT for x in rate]); ax.set_title("Cancelled share of gross value",loc="left",fontweight="bold"); ax.set_xlabel("Share"); ax.xaxis.set_major_formatter(lambda x,pos:f"{x:.0%}")
    for ax in fig.axes[1:]:
        ax.spines[['top','right']].set_visible(False); ax.grid(axis='x',color=LINE,linewidth=.7); ax.set_axisbelow(True); ax.tick_params(labelsize=8)
    PREVIEW.parent.mkdir(parents=True,exist_ok=True); fig.savefig(PREVIEW,dpi=170,bbox_inches="tight",facecolor=PAPER); plt.close(fig)


def build_pdf(df):
    valid=df[df.revenue_usable_flag].copy(); delivered=valid[valid.order_status.eq("delivered")]
    gross=valid.revenue.sum(); realized=delivered.revenue.sum(); pipeline=valid.loc[valid.order_status.isin(['confirmed','shipped']),'revenue'].sum(); cancelled=valid.loc[valid.order_status.eq('cancelled'),'revenue'].sum()
    footwear=delivered.loc[delivered.category.eq("Footwear"),"revenue"].sum()/realized
    market=valid.groupby("country").revenue.sum(); can=valid[valid.order_status.eq("cancelled")].groupby("country").revenue.sum(); rates=(can/market).fillna(0)
    PDF.parent.mkdir(parents=True,exist_ok=True); c=canvas.Canvas(str(PDF),pagesize=letter); W,H=letter
    c.setFillColor(colors.HexColor(PAPER)); c.rect(0,0,W,H,fill=1,stroke=0)
    c.setFillColor(colors.HexColor(ACCENT)); c.rect(0,H-9,W,9,fill=1,stroke=0)
    c.setFillColor(colors.HexColor(INK)); c.setFont("Helvetica-Bold",22); c.drawString(42,H-58,"Wholesale performance: demand to delivery")
    c.setFillColor(colors.HexColor(MUTED)); c.setFont("Helvetica",9); c.drawString(42,H-77,"2024 executive one-pager | Synthetic wholesale data | USD")
    labels=[("DELIVERED VALUE",realized,ACCENT,"Realized-performance proxy"),("OPEN PIPELINE",pipeline,GOLD,"Confirmed + shipped"),("CANCELLED VALUE",cancelled,RISK,f"{cancelled/gross:.1%} of gross"),("GROSS ORDER VALUE",gross,INK,"All statuses")]
    x0=42; y=H-157; gap=9; cardw=(W-84-3*gap)/4
    for i,(label,val,color,note) in enumerate(labels):
        x=x0+i*(cardw+gap); c.setFillColor(colors.white); c.roundRect(x,y,cardw,60,7,fill=1,stroke=0); c.setStrokeColor(colors.HexColor(LINE)); c.roundRect(x,y,cardw,60,7,fill=0,stroke=1)
        c.setFillColor(colors.HexColor(MUTED)); c.setFont("Helvetica-Bold",6.7); c.drawString(x+9,y+45,label)
        c.setFillColor(colors.HexColor(color)); c.setFont("Helvetica-Bold",16); c.drawString(x+9,y+23,money(val))
        c.setFillColor(colors.HexColor(MUTED)); c.setFont("Helvetica",6.8); c.drawString(x+9,y+9,note)
    c.setFillColor(colors.HexColor(INK)); c.setFont("Helvetica-Bold",12); c.drawString(42,H-188,"Three decisions the data supports")
    insights=[
        ("01", "Convert the pipeline deliberately", f"{money(pipeline)} remains confirmed or shipped - nearly the size of delivered value.", "ACTION", "Track ageing and status conversion by market and channel before treating demand as realized performance."),
        ("02", "Protect the footwear engine; broaden baskets", f"Footwear contributes {footwear:.0%} of delivered value, creating both a strength and a concentration dependency.", "ACTION", "Protect availability, then test adjacent-category bundles with Sports Chains and Superstores."),
        ("03", "Target cancellation diagnostics", f"Chile and Peru have the highest cancelled shares of gross value ({rates['Chile']:.0%} and {rates['Perú']:.0%}).", "ACTION", "Diagnose inventory, service-level, credit, and confirmation causes before increasing demand-generation spend."),
    ]
    y=H-226
    for num,title,evidence,tag,action in insights:
        c.setFillColor(colors.white); c.roundRect(42,y-118,W-84,108,8,fill=1,stroke=0); c.setStrokeColor(colors.HexColor(LINE)); c.roundRect(42,y-118,W-84,108,8,fill=0,stroke=1)
        c.setFillColor(colors.HexColor(ACCENT)); c.setFont("Helvetica-Bold",13); c.drawString(55,y-34,num)
        c.setFillColor(colors.HexColor(INK)); c.setFont("Helvetica-Bold",11); c.drawString(86,y-33,title)
        wrap(c,evidence,86,y-51,W-150,size=8.7,leading=11,color=INK)
        c.setFillColor(colors.HexColor(ACCENT)); c.setFont("Helvetica-Bold",6.5); c.drawString(86,y-79,tag)
        wrap(c,action,121,y-79,W-185,size=8.2,leading=10,color=MUTED)
        y-=121
    c.setFillColor(colors.HexColor("#F1EEE7")); c.roundRect(42,68,W-84,67,7,fill=1,stroke=0)
    c.setFillColor(colors.HexColor(INK)); c.setFont("Helvetica-Bold",8); c.drawString(54,116,"HOW TO READ THIS PAGE")
    method="Delivered value is the sum of valid lines marked delivered. Open pipeline is confirmed + shipped. Gross includes all statuses. Twelve missing-quantity lines are retained and excluded from value metrics; no quantity is imputed. Descriptive synthetic data do not support causal claims."
    wrap(c,method,54,101,W-108,size=7.6,leading=10,color=MUTED)
    c.setFillColor(colors.HexColor(MUTED)); c.setFont("Helvetica",6.7); c.drawString(42,42,"Recommended next data: targets, margin, currency, returns, fulfilment SLA, inventory history, account potential, and multi-year transactions.")
    c.save()


if __name__ == "__main__":
    data=pd.read_parquet(DATA); build_preview(data); print(PREVIEW)
