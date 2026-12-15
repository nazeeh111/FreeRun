"""Create tabular material for the paper exclusively from the verified CSV files."""

import argparse
import csv
import math
from pathlib import Path

from bench.campaign import ARMS, BUDGETS, hashfile, read

from .audit import need

LABELS = {
    "native": "Single",
    "freehand": "Freehand",
    "repeated": "Repeated",
    "retry": "Retry",
    "adaptive": "Adaptive",
    "branch": "Rebuild",
    "prefix": "Prefix",
    "salvage": "Transfer",
    "choice": "Choice",
    "price3": "Import at 3",
}
TIERS = {"medium": "Lex64", "large": "Lex128", "qwen": "Qwen3"}
END = r" \\"
B = r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}"
E = r"\end{tabular*}"
MID = r"\midrule"


def row(*items):
    return " & ".join(str(i) for i in items) + END


def table(caption, ref, columns, head, rows, *, size="small"):
    return "\n".join(
        [
            r"\begin{table}[ht]",
            r"\centering" + chr(92) + size,
            r"\caption{" + caption + "}",
            r"\label{" + ref + "}",
            B + columns + "@{}}",
            r"\toprule",
            row(*head),
            MID,
            *rows,
            r"\bottomrule",
            E,
            r"\end{table}",
            "",
        ]
    )


def pct(x):
    return f"{float(x) * 100:.1f}"


def signed(x):
    x = float(x)
    return "$" + (f"{x:+.2f}" if abs(x) > 0.0049 else "0.00") + "$"


def mixture_table(base, contrast):
    data = read(base / "spending.json")
    need(data["jobs_sha256"] == hashfile(base / "jobs.csv"), "changed spending data")
    rows = []
    for a in ("salvage", "branch", "prefix", "retry", "repeated"):
        r = data["policies"][a]
        focal = a == "salvage"
        rows.append(
            row(
                LABELS[a],
                pct(r["probability_96"]),
                f"{100 * r['projected_rate']:.2f}",
                "---" if focal else signed(contrast("salvage", a)["delta_pp"]),
                "---" if focal else signed(r["transfer_minus_policy_pp"]),
                "---" if focal else f"$[{r['lo_pp']:.2f}, {r['hi_pp']:.2f}]$",
            )
        )
    return table(
        r"Cap mixtures at a mean of "
        + f"{data['target_units']:.2f}"
        + r" units. The two differences are transfer minus the row policy in points, first at matched caps and then at equal mean spending. Intervals describe the latter.",
        "tab:mixtures",
        "lrrrrr",
        [
            "Policy",
            r"High cap (\%)",
            r"Pass (\%)",
            r"$\Delta$ cap",
            r"$\Delta$ spend",
            r"95\% CI",
        ],
        rows,
    )


def make(out, base):
    with (base / "completion.csv").open() as f:
        summary = {(r["group"], r["arm"]): r for r in csv.DictReader(f)}
    with (base / "contrasts.csv").open() as f:
        comp = {
            (r["group"], r["contrast"], r["left"], r["right"]): r
            for r in csv.DictReader(f)
        }

    def get(arm, group="all"):
        return summary[group, arm]

    def delta(a, b, group="all", metric="arm"):
        return comp[group, metric, a, b]

    need(all(int(get(a)["n"]) == 2160 for a in ARMS), "wrong denominator")
    rows = []
    for a in ARMS:
        r = get(a)
        rows.append(
            row(
                LABELS[a],
                r["complete"],
                r["passed"],
                pct(r["rate"]),
                f"[{pct(r['lo'])}, {pct(r['hi'])}]",
                f"{float(r['mean_units']):.1f}",
                f"{float(r['mean_ms']) / 1000:.2f}",
            )
        )
    overall = table(
        r"Complete exports and final passes per 2,160 jobs. Rates and intervals are percentages. Units and wall seconds are means per job.",
        "tab:overall",
        "lrrrrrr",
        ["Policy", "Public", "Final", "Rate", r"95\% CI", "Units", "Time"],
        rows,
    )
    rows = []
    for tier, label in TIERS.items():
        for cap in BUDGETS:
            group = f"{tier}/{cap}"
            r = delta("salvage", "branch", group)
            rows.append(
                row(
                    label,
                    cap,
                    *(
                        pct(get(a, group)["rate"])
                        for a in (
                            "native",
                            "repeated",
                            "retry",
                            "adaptive",
                            "branch",
                            "prefix",
                            "salvage",
                        )
                    ),
                    signed(r["delta_pp"]),
                )
            )
    rows.append(MID)
    for d, label in [
        ("coding", "Code"),
        ("science", "Science"),
        ("automation", "Events"),
    ]:
        group = f"domain={d}"
        r = delta("salvage", "branch", group)
        rows.append(
            row(
                label,
                "Both",
                *(
                    pct(get(a, group)["rate"])
                    for a in (
                        "native",
                        "repeated",
                        "retry",
                        "adaptive",
                        "branch",
                        "prefix",
                        "salvage",
                    )
                ),
                signed(r["delta_pp"]),
            )
        )
    subsets = table(
        r"Final pass rates (\%) by scorer and cap ($n=360$ per policy), then by domain ($n=720$). The last column is transfer minus rebuild in percentage points. Repeat denotes two Freehand runs.",
        "tab:strata",
        "lrrrrrrrrr",
        [
            "Group",
            "Cap",
            "Single",
            "Repeat",
            "Retry",
            "Adapt.",
            "Rebuild",
            "Prefix",
            "Transfer",
            r"$\Delta$",
        ],
        rows,
        size="footnotesize",
    )
    rows = []
    for a in ARMS:
        r = get(a)
        rows.append(
            row(
                LABELS[a],
                *(
                    f"{int(r[k]):,}"
                    for k in (
                        "turns",
                        "builds",
                        "rejected",
                        "imports",
                        "checks",
                        "failed_spend",
                        "spent",
                    )
                ),
            )
        )
    costs = table(
        r"Completed job records, including failed branches and discarded attempts. Reject counts rejected builds. Failed counts units on failed branches including their creation. Checks cover admission, import and export.",
        "tab:costs",
        "lrrrrrrr",
        ["Policy", "Turns", "Builds", "Reject", "Imports", "Checks", "Failed", "Units"],
        rows,
        size="footnotesize",
    )

    contrasts = [
        ("salvage", "branch"),
        ("salvage", "prefix"),
        ("salvage", "retry"),
        ("salvage", "repeated"),
        ("salvage", "native"),
        ("salvage", "adaptive"),
        ("branch", "retry"),
        ("native", "adaptive"),
    ]
    cells = [delta(a, b) for a, b in contrasts]
    bound = 5 * max(
        1,
        math.ceil(max(abs(float(r[k])) for r in cells for k in ("lo_pp", "hi_pp")) / 5),
    )

    def coord(v):
        return 72 + float(v) * 70 / bound

    def whisker(r):
        low, high, mid = [coord(r[k]) for k in ("lo_pp", "hi_pp", "delta_pp")]
        return (
            r"\begin{picture}(144,10)"
            + r"\put(72,-3){\color[gray]{.70}\rule{.5pt}{17pt}}"
            + r"\put("
            + f"{low:.2f}"
            + r",5){\rule{"
            + f"{max(0.35, high - low):.2f}"
            + r"pt}{.7pt}}"
            + "".join(
                r"\put(" + f"{u:.2f}" + r",3){\rule{.65pt}{5pt}}" for u in [low, high]
            )
            + r"\put("
            + f"{mid - 2.5:.2f}"
            + r",2.8){\rule{5pt}{5pt}}\end{picture}"
        )

    rows = [
        row(
            LABELS[a] + " $-$ " + LABELS[b],
            r["wins"],
            r["losses"],
            whisker(r),
            signed(r["delta_pp"]),
            f"$[{float(r['lo_pp']):.2f}, {float(r['hi_pp']):.2f}]$",
        )
        for (a, b), r in zip(contrasts, cells, strict=True)
    ]
    paired = table(
        r"Paired contrasts per 2,160 jobs. The square marks the difference in percentage points. Lines show the task bootstrap interval. The vertical reference is zero.",
        "tab:pairs",
        "lrrcrr",
        [
            "First $-$ second",
            "Wins",
            "Losses",
            r"\makebox[144pt]{$-"
            + str(bound)
            + r"$\hfill 0\hfill $+"
            + str(bound)
            + "$}",
            r"$\Delta$",
            r"95\% CI",
        ],
        rows,
        size="footnotesize",
    )
    rows = []
    for a in (
        "native",
        "repeated",
        "retry",
        "adaptive",
        "branch",
        "prefix",
        "salvage",
        "choice",
    ):
        r = delta("96", "48", metric=a)
        rows.append(
            row(
                LABELS[a],
                pct(get(a, "cap=48")["rate"]),
                pct(get(a, "cap=96")["rate"]),
                signed(r["delta_pp"]),
                f"$[{float(r['lo_pp']):.2f}, {float(r['hi_pp']):.2f}]$",
                pct(get(a)["any3"]),
                pct(get(a)["all3"]),
            )
        )
    budget = table(
        r"Completion (\%) and paired change (points). Any and all summarize three search seeds over both caps. Adaptive search is deterministic.",
        "tab:budgets",
        "lrrrrrr",
        ["Policy", "48", "96", r"$\Delta$", r"95\% CI", "Any of 3", "All 3"],
        rows,
    )
    for k, v in {
        "mixtures": mixture_table(base, delta),
        "overall": overall,
        "strata": subsets,
        "costs": costs,
        "paired": paired,
        "budgets": budget,
    }.items():
        (out / (k + ".tex")).write_text(v)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("results", type=Path)
    p.add_argument("paper", type=Path)
    args = p.parse_args()
    make(args.paper, args.results)
