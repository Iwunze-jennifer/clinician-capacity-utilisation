# Clinician capacity utilisation: the average that is wrong before you start

Scheduling systems hold a diary as fixed-length slots. An appointment can occupy
several consecutive slots. In most systems the appointment's booked length is
written onto **every slot it occupies**, not divided between them.

That one detail quietly breaks every average taken off the slot table, and it
breaks them upwards, because long appointments are counted more times than short
ones. It does not break totals, which is why it survives a sense check.

This project builds a diary with that shape, shows the error, fixes it, and then
asks the question the corrected data makes answerable: when booked time is not
used, is the template wrong or is delivery failing?

> **The data here is generated.** `generate_data.py` writes it from a fixed seed.
> No real organisation, clinician or patient is represented, and none of the
> numbers below describe anyone's actual service.

---

## 1. The grain error

Average booked appointment length, measured two ways over 21,800 appointments
across 56,576 slots.

| Service | Off the slot table | Per appointment | Overstated by |
|---|---:|---:|---:|
| **All services** | **75.0 min** | **58.9 min** | **27.3%** |
| ADHD Follow-up | 38.7 | 35.1 | 10.3% |
| Medication Review | 38.5 | 34.9 | 10.3% |
| Therapy Session | 67.3 | 65.3 | 3.1% |
| Titration Review | 67.2 | 65.2 | 3.1% |
| ADHD Assessment | 96.5 | 95.1 | 1.5% |
| Autism Assessment | 125.9 | 124.9 | 0.8% |

![Average booked length at two grains](charts/grain-error.png)

Two things worth drawing out.

**The error is largest with no service filter.** Split by service it looks like a
rounding problem, between 1% and 10%. Unsplit it is 27%, because the mix itself
is distorted: a two-hour assessment contributes four rows and a half-hour review
contributes one. The dashboard tile with no filter on it is the one that lies
most.

**It is smallest for the longest appointments**, which is the opposite of the
intuition. The error is driven by variation in how many slots an appointment
occupies, not by how long it is.

The fix is to divide the booked length by the number of slots held, in SQL:

```sql
CAST(av.appointment_length_mins AS REAL) / s.slots_held
```

Apportioned this way the parts sum back to the whole, so totals stay correct at
slot grain and averages become correct too.

---

## 2. Median beside mean, always

With the grain fixed, booked time can be compared to delivered time. Doing that
with the mean alone hides which problem you have.

| Service | Booked | Median delivered | Mean delivered | Median − mean | Median as % of booked |
|---|---:|---:|---:|---:|---:|
| Titration Review | 65.2 | 29.0 | 29.4 | −0.4 | **44.5%** |
| Medication Review | 35.0 | 26.0 | 25.9 | +0.1 | 74.2% |
| ADHD Follow-up | 35.1 | 27.0 | 27.6 | −0.6 | 76.9% |
| Therapy Session | 65.2 | 55.0 | **50.8** | **+4.2** | 84.3% |
| ADHD Assessment | 95.1 | 85.0 | 84.9 | +0.1 | 89.4% |
| Autism Assessment | 124.8 | 114.0 | **118.8** | **−4.8** | 91.4% |

![Booked against delivered](charts/median-vs-mean.png)

Three different shapes, needing three different responses:

**Titration Review — the template is wrong.** The median appointment is 29
minutes in a slot booked for 65. Median and mean agree, so this is not a tail,
it is every single appointment. Nothing is going wrong operationally. The diary
is simply reserving twice the time the work takes, and the fix is a scheduling
change, not a clinical one.

**Therapy Session — a tail of early finishes.** Median 55 against a mean of 50.8.
The typical session runs close to its booking; a minority collapse early and drag
the mean down. Re-templating this service would be the wrong move, because the
template is right for most of it. The question is why some sessions end at
fifteen minutes.

**Autism Assessment — a tail of overruns.** Mean above median, the mirror image.
The typical assessment fits; a minority run well over and will be pushing into
whatever is booked next.

Reported on the mean alone, Therapy and Autism would both have shown up as
"about 85 to 90% of booked time used" and been treated as the same problem. They
are opposite problems.

---

## 3. Where the diary time actually goes

| | Hours | Share of offered |
|---|---:|---:|
| Offered | 28,288 | 100% |
| Never booked | 6,694 | 23.7% |
| Booked, then cancelled or not attended | 3,870 | 13.7% |
| Booked and kept, but not used | 3,923 | 13.9% |
| Delivered | 13,801 | 48.8% |

Utilisation is three different numbers depending on which question is being
asked, and they are routinely quoted interchangeably:

- **76% booked** — how well the diary fills. A booking problem if low.
- **62% kept** — what survives cancellation. An attendance problem if low.
- **49% delivered** — time actually spent with a patient. A template problem if
  the gap to "kept" is large.

The gap between kept and delivered is 13.9 percentage points, and section 2
says where almost all of it sits.

---

## Running it

No dependencies beyond the standard library and matplotlib.

```bash
python3 generate_data.py     # writes data/*.csv from a fixed seed
python3 run_analysis.py      # loads into SQLite, runs analysis.sql, writes charts
```

| File | What it is |
|---|---|
| `generate_data.py` | Builds the synthetic diary, including the repeated-length trap |
| `analysis.sql` | Every query, each with a one-line description of what it does |
| `run_analysis.py` | Loads the CSVs with explicit column types, runs the SQL, draws the charts |
| `results.txt` | Output of the last run |

---

## Two things I would flag in a review of my own work

**Column types are load-bearing.** The first version of this loaded every CSV
column as text, and SQLite sorted `"99"` above `"138"`. The medians came out
plausible and wrong, which is the worst way to be wrong. `run_analysis.py` now
declares types explicitly, and the empty strings become `NULL` rather than
sorting as the smallest value.

**This says nothing about demand.** Low utilisation looks like waste and might be
deliberate: capacity held open for urgent referrals is unbooked by design. Every
number here describes supply. Concluding anything about efficiency would need
the waiting list beside it, and that is not in this dataset.
