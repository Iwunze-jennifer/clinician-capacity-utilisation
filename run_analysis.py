"""
Load the generated CSVs into SQLite, run analysis.sql, print every result and
write the two charts used in the README.
"""

import csv
import sqlite3
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).parent
DATA = HERE / "data"
CHARTS = HERE / "charts"

INK = "#1f2a37"
MUTED = "#8a94a6"
ACCENT = "#2e6f9e"
WARN = "#b4553f"


# Column types matter. Loaded as text, "99" sorts above "138" and every median
# and comparison is silently wrong.
SCHEMA = {
    "clinician": [
        ("clinician_id", "TEXT"), ("contract_type", "TEXT"),
        ("fill_rate", "REAL"), ("days_per_week", "INTEGER"),
    ],
    "availability": [
        ("clinician_id", "TEXT"), ("slot_start", "TEXT"),
        ("slot_minutes", "INTEGER"), ("appointment_id", "TEXT"),
        ("appointment_length_mins", "INTEGER"),
    ],
    "appointment": [
        ("appointment_id", "TEXT"), ("clinician_id", "TEXT"),
        ("service", "TEXT"), ("appointment_date", "TEXT"), ("status", "TEXT"),
        ("booked_length_mins", "INTEGER"), ("actual_length_mins", "INTEGER"),
    ],
}


def load() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    for name, cols in SCHEMA.items():
        path = DATA / f"{name}.csv"
        if not path.exists():
            sys.exit(f"missing {path}. Run generate_data.py first.")
        con.execute(
            f"CREATE TABLE {name} "
            f"({', '.join(f'{c} {t}' for c, t in cols)})"
        )
        with path.open() as f:
            rows = list(csv.DictReader(f))

        def cast(value, sql_type):
            if value == "":
                return None if sql_type != "TEXT" else ""
            if sql_type == "INTEGER":
                return int(value)
            if sql_type == "REAL":
                return float(value)
            return value

        con.executemany(
            f"INSERT INTO {name} VALUES ({', '.join('?' * len(cols))})",
            [tuple(cast(r[c], t) for c, t in cols) for r in rows],
        )
    con.commit()
    return con


def show(con, view, title):
    cur = con.execute(f"SELECT * FROM {view}")
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    widths = [max(len(c), *(len(str(r[i])) for r in rows)) for i, c in enumerate(cols)]
    print(f"\n{title}")
    print("-" * (sum(widths) + 3 * len(cols)))
    print("   ".join(c.ljust(widths[i]) for i, c in enumerate(cols)))
    for r in rows:
        print("   ".join(str(v).ljust(widths[i]) for i, v in enumerate(r)))
    return cols, rows


def style(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(MUTED)
    ax.tick_params(colors=INK, labelsize=9)
    ax.yaxis.grid(True, color="#e8ebf0", linewidth=0.8)
    ax.set_axisbelow(True)


def chart_error(rows):
    services = [r[0] for r in rows]
    naive = [r[1] for r in rows]
    true = [r[2] for r in rows]
    y = range(len(services))
    fig, ax = plt.subplots(figsize=(8, 4.2))
    h = 0.38
    ax.barh([i + h / 2 for i in y], naive, height=h, color=WARN,
            label="Counted off the slot table")
    ax.barh([i - h / 2 for i in y], true, height=h, color=ACCENT,
            label="Counted per appointment")
    ax.set_yticks(list(y), services)
    ax.set_xlabel("Average booked length, minutes", color=INK, fontsize=9)
    ax.set_title("The same average, measured at two different grains",
                 color=INK, fontsize=11, loc="left", pad=12)
    ax.legend(frameon=False, fontsize=9, loc="lower right")
    style(ax)
    fig.tight_layout()
    fig.savefig(CHARTS / "grain-error.png", dpi=160)
    plt.close(fig)


def chart_median(rows):
    services = [r[0] for r in rows]
    booked = [r[2] for r in rows]
    median = [r[3] for r in rows]
    mean = [r[4] for r in rows]
    y = range(len(services))
    fig, ax = plt.subplots(figsize=(8, 4.2))
    for i in y:
        ax.plot([median[i], booked[i]], [i, i], color="#d6dbe3", linewidth=5,
                solid_capstyle="round", zorder=1)
    ax.scatter(booked, list(y), s=55, color=MUTED, zorder=3, label="Booked")
    ax.scatter(mean, list(y), s=55, color=WARN, zorder=3, label="Mean delivered")
    ax.scatter(median, list(y), s=55, color=ACCENT, zorder=4, label="Median delivered")
    ax.set_yticks(list(y), services)
    ax.set_xlabel("Minutes", color=INK, fontsize=9)
    ax.set_title("Booked against delivered: median and mean tell different stories",
                 color=INK, fontsize=11, loc="left", pad=12)
    ax.legend(frameon=False, fontsize=9, loc="lower right")
    style(ax)
    fig.tight_layout()
    fig.savefig(CHARTS / "median-vs-mean.png", dpi=160)
    plt.close(fig)


def main():
    CHARTS.mkdir(exist_ok=True)
    con = load()
    con.executescript((HERE / "analysis.sql").read_text())

    show(con, "q1_naive_average", "1. Average booked length, read off the slot table")
    show(con, "q2_true_average", "2. The same thing, read at appointment grain")
    _, err = show(con, "q3_error", "3. The size of the error")
    _, med = show(con, "q4_median_and_average", "4. Median beside mean on delivered length")
    show(con, "q5_utilisation", "5. Utilisation three ways, by month")
    show(con, "q6_where_time_goes", "6. Where the diary time goes in total")

    chart_error(err)
    chart_median(med)
    print(f"\ncharts written to {CHARTS}")


if __name__ == "__main__":
    main()
