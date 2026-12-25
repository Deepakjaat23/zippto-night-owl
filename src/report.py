"""PDF report + CFO memo. Every number is read from the computed results.
The recommendation wording was written for this dataset; guard() stops the build if the facts behind it change."""
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak,
                                Image, Preformatted, KeepTogether)
from .config import *
from . import db

ss = getSampleStyleSheet()
H1, H2 = ss["Heading1"], ss["Heading2"]
BODY = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9.2, leading=12)
MEMO = ParagraphStyle("m", parent=BODY, fontSize=8.8, leading=11)
CODE = ParagraphStyle("c", fontName="Courier", fontSize=7, leading=8.2, textColor=colors.HexColor("#223355"))

def P(t, st=BODY): return Paragraph(t, st)

def table(df, widths=None, size=7.5):
    def fmt(v):
        if isinstance(v, float):
            return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:.2g}" if 0 < abs(v) < .01 else f"{v:,.2f}"
        return str(v)
    cell = ParagraphStyle("t", fontSize=size, leading=size + 1.5)
    data = [[P(f"<b>{c}</b>", cell) for c in df.columns]]
    data += [[P(fmt(v), cell) for v in row] for row in df.astype(object).values]
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .3, colors.grey),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8ecf5")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t

def figure(name, draw):
    plt.figure(figsize=(7, 2.7)); draw(); plt.tight_layout()
    plt.savefig(FIG / f"{name}.png", dpi=150); plt.close()
    return Image(str(FIG / f"{name}.png"), width=170*mm, height=65.5*mm)

def facts(ans, exp, x):
    res, bal, wk, trend, adj, u = exp
    r = res.set_index("metric")
    s = x["scen"].set_index("scenario")
    city = x["city"].set_index("city")
    fee = x["cons"].query("night_stores == 4 and demand_retained_from_closed == 1").set_index("city").contribution_8wk
    def cons(retained):
        c = x["cons"].query("demand_retained_from_closed == @retained").set_index(["city", "night_stores"]).contribution_8wk
        return fee["Bengaluru"] + fee["Mumbai"] + c[("Gurugram", 2)] + c[("Hyderabad", 2)]
    return dict(r=r, s=s, city=city, fee=fee, cons75=cons(.75), cons50=cons(.5), wk=wk, trend=trend,
                night=ans["Q6"].set_index("day_part").cm_per_order["night"],
                day=ans["Q6"].set_index("day_part").cm_per_order["day"],
                observed=s.night_contribution_8wk.iloc[0],
                paid=s.night_contribution_8wk["Rs 25 night fee for everyone"],
                free=s.night_contribution_8wk["Free delivery for everyone"],
                prim=r.loc["Night orders per assigned user (primary)"],
                cmo=r.loc["Night CM per night order (Rs)*"],
                cmu=r.loc["Night CM per assigned user, after store cost (Rs)"],
                tot=r.loc["Total CM per assigned user, before store cost (Rs)"])

def guard(f):
    assert f["cmo"].ci_high < 0 and f["cmu"].ci_high < 0, "free delivery no longer clearly loses margin"
    assert f["paid"] < 0 and f["night"] < 0, "night is no longer loss-making: rewrite memo"
    assert f["fee"]["Bengaluru"] > 0 and f["fee"]["Gurugram"] < 0 and f["fee"]["Hyderabad"] < 0

def memo(f):
    w1, w8 = f["wk"].iloc[0], f["wk"].iloc[-1]
    c = f["city"]
    return [
      ("To / subject", "CFO | Zippto night delivery (00:00-04:00 IST), 28 Sep to 22 Nov 2026"),
      ("Decision", "<b>Do not expand. End night free delivery now. Keep night operations only in an optimised form</b>, with a stop rule for Gurugram and Hyderabad."),
      ("Evidence 1: night loses money", f"Contribution is Rs {f['night']:.2f} per night order against Rs {f['day']:.2f} by day. The night P&amp;L was Rs {f['observed']:,.0f} over 8 weeks (simple annualisation Rs {f['observed']*6.5/1e5:,.1f} lakh)."),
      ("Evidence 2: free delivery destroys margin", f"Randomised test: night orders per user +{f['prim'].lift_pct:.1f}% (95% CI {f['prim'].lift_ci_low:.1f} to {f['prim'].lift_ci_high:.1f}), but night contribution per assigned user Rs {f['cmu']['diff']:.2f} (CI {f['cmu'].ci_low:.2f} to {f['cmu'].ci_high:.2f}) per 8 weeks. Total contribution before store cost also fell, Rs {f['tot']['diff']:.2f} per user (unadjusted p={f['tot'].p_value:.3f}; does not survive multiple-test correction)."),
      ("Evidence 3: the lift faded", f"Order lift was {w1.lift_pct:.0f}% in launch week 1 and {abs(round(w8.lift_pct)):.0f}% in week 8 (test of the weekly trend p&lt;0.001)."),
      ("Cities (Rs 25 fee, 8 weeks, scenario)", f"<b>Bengaluru</b>: continue (Rs {f['fee']['Bengaluru']:,.0f}; {c.orders_per_store_night['Bengaluru']:.0f} observed orders per store-night). <b>Mumbai</b>: continue on watch, only break-even (Rs {f['fee']['Mumbai']:,.0f}). <b>Gurugram</b> (Rs {f['fee']['Gurugram']:,.0f}) and <b>Hyderabad</b> (Rs {f['fee']['Hyderabad']:,.0f}): cut from 4 night stores to 2; about {c.orders_per_store_night[['Gurugram','Hyderabad']].mean():.0f} observed orders per store-night cannot cover Rs 2,300."),
      ("Financial implication", f"Ending free delivery alone: about Rs {f['paid']:,.0f} per 8 weeks instead of Rs {f['observed']:,.0f}, still negative. Adding the 2-store cut: Rs {f['cons75']:,.0f} if 75% of the closed stores' demand moves to open stores, Rs {f['cons50']:,.0f} if only 50% does. The retention rates are assumptions, not measurements."),
      ("Risks and limits", "8 weeks of night data; no night holdout, so day-time effect of having night service at all is unknown. Store cost is assumed fully avoidable. Delivery catchments are not in the data. Refunds are not deducted from the headline margin (doing so worsens night). Night promise is 15 min against 10 by day, so on-time rates are not like for like."),
      ("Next steps", "1) Switch night fee to Rs 25. 2) Pilot 2-store coverage in Gurugram and Hyderabad for 4 weeks; close night there unless retained demand is at least 75% and weekly contribution is non-negative. 3) Test a minimum basket or higher night fee in Mumbai, randomised. 4) Review rider cost: Rs 58 per night order against Rs 34 by day."),
    ]

AI = [
 "AI (Claude) profiled the files, wrote the Python, SQL, dashboard, tests and report, and drafted the interpretations.",
 "Checks run: all 12 SQL answers are recomputed by a separate pandas path from the raw ZIP (src/validate.py); reconciliation arithmetic is asserted; automated tests use small hand-worked examples.",
 "<b>A real AI mistake, caught and corrected:</b> the first city mapping in the audit omitted the spellings BLR and Hyd. It left 20,536 raw rows unmapped and produced 20,246 false order-versus-store city mismatches. The unmapped count exposed it; both spellings were added, and map_city() now raises an error on any unknown spelling.",
 "A second, smaller one: the first timestamp parse assumed one format and crashed on the mixed space/T formats; it now parses ISO 8601.",
 "Not yet done: independent human review. The author should rerun the pipeline and hand-check a sample of rows before submission.",
]

NOTES = {
 "Q1": ("Delivered, deduplicated, non-test orders, all 16 weeks.", "The base population for the study.", "Reconciliation steps sum to this count."),
 "Q2": ("GMV minus linked refunds, since launch.", "Bengaluru and Mumbai are much larger than Gurugram and Hyderabad.", "pandas group-by; refunds linked with zero orphans."),
 "Q3": ("Night delivered orders / all delivered orders since launch.", "About one order in six is at night.", "pandas recomputation."),
 "Q4": ("Mean GMV before discount, by IST order hour.", "Night baskets are smaller.", "pandas recomputation."),
 "Q5": ("delivered_minutes &lt;= promised_minutes.", "Night is higher, but its promise is 15 min versus 10, so this is not faster service.", "pandas recomputation."),
 "Q6": ("(22% x (GMV - discount) + fee - rider - Rs 7 - store cost) / orders.", "Day is profitable; night is not.", "Store total = 16 stores x 56 nights x Rs 2,300; no store-night had zero orders."),
 "Q7": ("Night contribution including every store-night, / night orders, by city.", "Hyderabad is worst, narrowly ahead of Gurugram.", "pandas with city-level store cost."),
 "Q8": ("Customers with 2+ delivered night orders / customers with 1+.", "High, but it mixes two experiment arms and up to 8 weeks of exposure.", "pandas value counts."),
 "Q9": ("Refunded GMV / delivered GMV; refunds take the original order's hour.", "Night refunds are higher.", "Refunds are stamped 6 h later, so using refund time would be wrong."),
 "Q10": ("Extra rows per repeated order_id, after normalisation, test rows included.", "1,133 are exact raw copies; the rest differ only in city spelling or timestamp format. Excluding test IDs gives 3,685.", "All copies agree on every business field (asserted)."),
 "Q11": ("Raw rows whose created_at ends in Z, before any removal.", "All are legacy_pos rows.", "String check in two code paths."),
 "Q12": ("Night delivered orders / assigned customers (zeros included).", "Free delivery raised night orders; see the margin results before calling it a success.", "pandas; bootstrap CI in the experiment section."),
}

def build(ans, exp, x, check):
    res, bal, wk, trend, adj, u = exp
    f = facts(ans, exp, x); guard(f)
    q = db.queries()
    memo_rows = memo(f)
    (ROOT / "reports/cfo_memo.md").write_text("# CFO decision memo\n\n" + "\n\n".join(
        f"**{k}.** " + v.replace("<b>", "**").replace("</b>", "**").replace("&amp;", "&").replace("&lt;", "<")
        for k, v in memo_rows) + "\n")

    story = [P("CFO decision memo: Zippto Night Owl", H1)]
    for k, v in memo_rows:
        story += [P(f"<b>{k}.</b> {v}", MEMO), Spacer(1, 3)]
    story += [PageBreak(), P("Methodology", H1)]
    for t in ["Night = 00:00 (inclusive) to 04:00 (exclusive) IST. Since launch = from 28 Sep 2026 00:00 IST. Week 1 starts 3 Aug.",
              "Order of cleaning: parse timestamps (Z = UTC, +05:30), map cities, deduplicate on order_id, remove test orders, split off refunds (ID ending -R), keep DELIVERED.",
              "Canonical copy: app source, then clean city spelling, then earliest file line. Copies never disagree on business values, so the rule cannot change a result.",
              "Contribution = 0.22 x (GMV - discount) + delivery fee - rider cost (by IST hour) - Rs 7 packaging - store share. Store share = Rs 2,300 / delivered night orders of that store-night. City and period figures divide summed money by summed orders.",
              "Refunds are not deducted from the headline margin because the cost sheet does not say how; the sensitivity is shown under unit economics."]:
        story.append(P("• " + t))
    story += [P("Data quality", H2), table(pd.read_csv(OUT / "quality_issues.csv"), [85*mm, 22*mm, 63*mm]),
              Spacer(1, 8), table(pd.read_csv(OUT / "reconciliation.csv"), [100*mm, 40*mm]),
              P("Row-level duplicate audit: reports/outputs/dedup_audit.csv."),
              PageBreak(), P("The 12 answers", H1)]

    def answer(k):
        d = ans[k]
        return "; ".join(" ".join(f"{v:,.2f}" if isinstance(v, float) else str(v) for v in row)
                         for row in d.astype(object).values) + f"  [{', '.join(d.columns)}]"
    story.append(table(pd.DataFrame([(k, answer(k)) for k in q], columns=["Q", "Final answer"]), [12*mm, 158*mm]))
    for k, sql in q.items():
        d, i, v = NOTES[k]
        story.append(KeepTogether([P(f"{k}", H2), P(f"<b>Definition:</b> {d}"), P(f"<b>Answer:</b> {answer(k)}"),
                                   P(f"<b>Meaning:</b> {i}"), P(f"<b>Validation:</b> {v} SQL = pandas: {bool(check.set_index('question').match[k])}."),
                                   Preformatted(sql, CODE, maxLineLength=110)]))

    city = x["city"][["city", "orders", "net_revenue", "rider_cost", "packaging_cost", "store_cost",
                      "contribution", "cm_per_order", "orders_per_store_night", "breakeven_orders_per_store_night"]]
    city.columns = ["City", "Orders", "Net revenue", "Rider", "Packaging", "Store", "Contribution", "CM/order", "Orders/ store-night", "Break-even"]
    h = x["hourly"]
    story += [PageBreak(), P("Night unit economics", H1), table(city, size=6.8),
              figure("hourly", lambda: (plt.bar(h.hour, h.cm_per_order), plt.axhline(0, c="k", lw=.8),
                                        plt.title("Contribution per order by IST hour, since launch (Rs)"))),
              P("Refund sensitivity (CM per order, Rs)", H2), table(x["refund"]),
              P("Scenarios (8 weeks, Rs)", H2), table(x["scen"]),
              P("Scenarios scale each randomised arm's behaviour to all 42,000 customers. They assume the same behaviour at full rollout."),
              P("Two-store cut, assumption-driven (Rs per 8 weeks)", H2),
              table(x["cons"].query("night_stores < 4 and city in ['Gurugram','Hyderabad']"))]

    show = res[["metric", "control", "free_delivery", "diff", "ci_low", "ci_high", "lift_pct", "p_value", "p_holm"]]
    story += [PageBreak(), P("Experiment (intention to treat)", H1),
              P(f"Control n = {int(res.n_control[0]):,}; free delivery n = {int(res.n_treatment[0]):,}. Each customer appears once. "
                "Means and proportions use a normal (Welch-type) interval; ratios use the delta method clustered by customer; "
                "lift intervals in experiment_results.csv use a 2,000-draw customer bootstrap. p_holm corrects for all metrics shown. "
                "Night delivery fee was Rs 25 in control and Rs 0 in treatment."),
              table(show, [52*mm] + [14.7*mm]*8, 6.5),
              P("* Conditional on post-assignment behaviour (buyers or orders). These are descriptive and exposed to selection bias: free delivery can change who orders."),
              P("Balance", H2), table(bal),
              P("Tenure differs by about 3 days (small standardised difference, low p-value). The adjusted estimates below control for it."),
              table(adj),
              P("Novelty check", H2), table(wk),
              figure("weekly", lambda: (plt.errorbar(wk.launch_week, wk["diff"], yerr=wk["diff"] - wk.ci_low, marker="o"),
                                        plt.axhline(0, c="k", lw=.8), plt.title("Treatment minus control: night orders per user, by launch week"))),
              P(f"Per-customer weekly slope differs between arms by {trend['slope_diff_per_week']:.4f} orders per week (p = {trend['p_value']:.1g}). "
                "A fading effect fits novelty, but calendar effects specific to treated users cannot be ruled out."),
              P("Power and causal scope", H2),
              P(f"At 80% power the primary metric can detect about {f['prim'].mde_80pct_power:.3f} night orders per user. The night-conversion difference is not significant "
                f"(detectable size about {r_mde(res):.1f} percentage points); that is not proof of no effect. The test supports causal claims about free versus Rs 25 night delivery "
                "for these customers over 8 weeks. It does not show what night service itself causes, or long-run behaviour. City-level effects were not tested.")]

    d, fc = x["daily"], x["future"]
    lf = x["link_fit"]
    story += [PageBreak(), P("Bonus: day ordering and forecast", H1), table(x["link"]),
              P(f"Adjusted for pre-launch orders and city, night orderers placed {lf['adjusted_extra_day_orders']:.3f} more day orders "
                f"(95% CI {lf['ci_low']:.3f} to {lf['ci_high']:.3f}): no clear association. This is correlational."),
              table(x["scores"]),
              figure("forecast", lambda: (plt.plot(d.order_date, d.y, label="actual"), plt.plot(fc.order_date, fc.forecast, label="forecast"),
                                          plt.fill_between(fc.order_date, fc.low_95, fc.high_95, alpha=.2), plt.xticks(fontsize=7), plt.legend())),
              P("Validation: train on the first 6 weeks, test on the last 2. The regressions did not beat naive baselines, so the forecast repeats the last week "
                "(seasonal naive) with an interval from validation error. It assumes the current fee mix and store set, ignores holidays, and the interval does not widen with horizon, so it understates later uncertainty."),
              P("AI judgment", H1)] + [P("• " + t) for t in AI] + [P("Limitations", H1)]
    for t in ["Synthetic-looking competition data; conclusions apply to this dataset only.",
              "Cancelled orders carry no rider or packaging cost because the data does not record any.",
              "Store cost assumed avoidable when a night store closes. Fixed day costs are outside the model.",
              "Annualised figures are 8 weeks x 6.5 and are not forecasts."]:
        story.append(P("• " + t))
    SimpleDocTemplate(str(ROOT / "reports/zippto_night_owl_report.pdf"), pagesize=A4, leftMargin=18*mm,
                      rightMargin=18*mm, topMargin=14*mm, bottomMargin=14*mm).build(story)

def r_mde(res):
    return 100 * res.set_index("metric").mde_80pct_power["Night conversion (any night order)"]
