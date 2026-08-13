"""Create a contemporary landscape executive one-pager."""

from pathlib import Path

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "pdf" / "business_one_pager.pdf"
INK = "#10211D"; GREEN = "#28695B"; MINT = "#8FC7B8"; LIME = "#CDE86B"
AMBER = "#D99C39"; RISK = "#D35F49"; PAPER = "#FAF9F5"; MUTED = "#64716D"


def money(v):
    return f"${v/1e6:.2f}M" if v >= 1e6 else f"${v/1e3:.0f}K"


def wrapped(c, text, x, y, width, font="Helvetica", size=8.5, leading=11, color=MUTED):
    words=text.split(); lines=[]; line=""
    for word in words:
        test=f"{line} {word}".strip()
        if stringWidth(test,font,size)<=width: line=test
        else: lines.append(line); line=word
    if line: lines.append(line)
    c.setFont(font,size); c.setFillColor(colors.HexColor(color))
    for item in lines: c.drawString(x,y,item); y-=leading
    return y


def build_modern_pdf(df: pd.DataFrame, output: Path = OUT) -> None:
    valid=df[df.revenue_usable_flag].copy(); delivered=valid[valid.order_status.eq("delivered")]
    gross=valid.revenue.sum(); realized=delivered.revenue.sum()
    pipeline=valid.loc[valid.order_status.isin(["confirmed","shipped"]),"revenue"].sum()
    cancelled=valid.loc[valid.order_status.eq("cancelled"),"revenue"].sum()
    footwear=delivered.loc[delivered.category.eq("Footwear"),"revenue"].sum()/realized
    total=valid.groupby("country").revenue.sum(); can=valid[valid.order_status.eq("cancelled")].groupby("country").revenue.sum(); rate=(can/total).fillna(0)
    W,H=landscape(letter); output.parent.mkdir(parents=True,exist_ok=True)
    c=canvas.Canvas(str(output),pagesize=(W,H)); c.setTitle("Wholesale Performance | Executive One-Pager")
    c.setFillColor(colors.HexColor(PAPER)); c.rect(0,0,W,H,fill=1,stroke=0)

    # Editorial hero
    hero_h=238; c.setFillColor(colors.HexColor(INK)); c.rect(0,H-hero_h,W,hero_h,fill=1,stroke=0)
    c.setFillColor(colors.HexColor(LIME)); c.circle(W-72,H-49,36,fill=1,stroke=0)
    c.setFillColor(colors.HexColor(INK)); c.setFont("Helvetica-Bold",8); c.drawCentredString(W-72,H-52,"2024")
    c.setFillColor(colors.HexColor(MINT)); c.setFont("Helvetica-Bold",7.4); c.drawString(42,H-38,"COMMERCIAL PERFORMANCE  /  EXECUTIVE PULSE")
    c.setFillColor(colors.white); c.setFont("Helvetica-Bold",28); c.drawString(42,H-82,"Strong demand. A delivery decision.")
    wrapped(c,"The commercial opportunity is not only generating orders - it is moving value through the lifecycle with less cancellation leakage.",42,H-103,400,size=10,leading=13,color="#C8D8D3")

    # Hero KPI and conversion ratio
    c.setFillColor(colors.HexColor(LIME)); c.setFont("Helvetica-Bold",43); c.drawRightString(W-48,H-116,money(realized))
    c.setFillColor(colors.HexColor("#C8D8D3")); c.setFont("Helvetica",8); c.drawRightString(W-48,H-133,"DELIVERED VALUE  /  REALIZED-PERFORMANCE PROXY")
    conversion=realized/gross
    c.setStrokeColor(colors.HexColor("#335049")); c.setLineWidth(5); c.line(W-278,H-162,W-48,H-162)
    c.setStrokeColor(colors.HexColor(LIME)); c.line(W-278,H-162,W-278+230*conversion,H-162)
    c.setFillColor(colors.white); c.setFont("Helvetica-Bold",8); c.drawString(W-278,H-181,f"{conversion:.0%} delivered")
    c.setFillColor(colors.HexColor("#9DB4AD")); c.setFont("Helvetica",8); c.drawRightString(W-48,H-181,f"{money(gross)} gross order value")

    # Lifecycle strip
    strip_y=H-218; start=42; avail=W-84; values=[realized,pipeline,cancelled]; labels=[("DELIVERED",GREEN),("OPEN PIPELINE",AMBER),("CANCELLED",RISK)]
    x=start
    for (label,color),value in zip(labels,values):
        width=avail*(value/gross); c.setFillColor(colors.HexColor(color)); c.rect(x,strip_y,width,8,fill=1,stroke=0)
        c.setFillColor(colors.white); c.setFont("Helvetica-Bold",7); c.drawString(x,strip_y+15,f"{label}  {money(value)}"); x+=width

    # Decision section
    y_top=H-275; c.setFillColor(colors.HexColor(GREEN)); c.setFont("Helvetica-Bold",7.5); c.drawString(42,y_top,"THREE DECISIONS THE DATA SUPPORTS")
    c.setFillColor(colors.HexColor(INK)); c.setFont("Helvetica-Bold",17); c.drawString(42,y_top-25,"Move from reporting value to managing value.")
    col_gap=30; col_w=(W-84-2*col_gap)/3; base_y=y_top-61
    insights=[
        ("01","Convert before creating more",f"{money(pipeline)} is still confirmed or shipped - almost equal to delivered value.","Add pipeline ageing and conversion SLAs by market and channel."),
        ("02","Protect the engine; reduce dependency",f"Footwear contributes {footwear:.0%} of delivered value: a growth engine and a portfolio concentration.","Protect availability, then use footwear as the anchor for adjacent-category bundles."),
        ("03","Treat cancellation as leakage",f"Chile and Peru show the highest cancelled shares of gross value ({rate['Chile']:.0%} and {rate['Perú']:.0%}).","Diagnose fulfilment, credit, inventory, and confirmation friction before adding demand spend."),
    ]
    for i,(num,title,evidence,action) in enumerate(insights):
        x=42+i*(col_w+col_gap)
        if i: c.setStrokeColor(colors.HexColor("#D9DDD9")); c.setLineWidth(.6); c.line(x-col_gap/2,base_y+8,x-col_gap/2,83)
        c.setFillColor(colors.HexColor([GREEN,AMBER,RISK][i])); c.setFont("Helvetica-Bold",23); c.drawString(x,base_y,num)
        c.setFillColor(colors.HexColor(INK)); c.setFont("Helvetica-Bold",12.4); c.drawString(x,base_y-30,title)
        wrapped(c,evidence,x,base_y-51,col_w,size=8.7,leading=11,color=INK)
        c.setFillColor(colors.HexColor(GREEN)); c.setFont("Helvetica-Bold",6.7); c.drawString(x,base_y-93,"RECOMMENDED MOVE")
        wrapped(c,action,x,base_y-108,col_w,size=8.2,leading=10,color=MUTED)

    # Footer, visually quiet
    c.setFillColor(colors.HexColor("#EEF1ED")); c.rect(0,0,W,55,fill=1,stroke=0)
    c.setFillColor(colors.HexColor(INK)); c.setFont("Helvetica-Bold",7); c.drawString(42,37,"READING THE METRICS")
    footer=("Delivered = valid order lines marked delivered. Open pipeline = confirmed + shipped. Gross = every status. "
            "Twelve missing-quantity lines remain in the master table and are excluded from value metrics; no quantity is imputed.")
    wrapped(c,footer,42,24,510,size=6.8,leading=8,color=MUTED)
    c.setFillColor(colors.HexColor(INK)); c.setFont("Helvetica-Bold",7); c.drawString(585,37,"NEXT DATA")
    wrapped(c,"Targets, margin, currency, returns, fulfilment SLA, inventory history, account potential, and multi-year transactions.",585,24,165,size=6.8,leading=8,color=MUTED)
    c.save()


if __name__ == "__main__":
    build_modern_pdf(pd.read_parquet(ROOT/"data"/"processed"/"orders_enriched.parquet"))
    print(OUT)
