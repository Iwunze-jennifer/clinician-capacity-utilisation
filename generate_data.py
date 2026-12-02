"""
Generate a synthetic clinician diary.

The shape deliberately reproduces one that is common in scheduling systems and
easy to get wrong: a diary is held as fixed-length slots, an appointment can
occupy several consecutive slots, and the appointment's booked length is
written onto EVERY slot it occupies rather than being divided between them.

Nothing here is real. No real organisation, clinician or patient is represented.
"""

import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path

RANDOM_SEED = 20261202
SLOT_MINUTES = 30
WEEKS = 26
START = date(2026, 1, 5)          # a Monday
OUT = Path(__file__).parent / "data"

# service -> (slot length the diary template uses, typical appointment length)
# Titration is the interesting one: the template books a 60 minute slot for an
# appointment that is routinely 30 minutes. Every other service is templated
# honestly. This is the pattern the analysis is built to find.
# short_tail: proportion that end far early, which pulls the MEAN below the median
# long_tail:  proportion that overrun badly, which pulls the MEAN above the median
# Titration has neither. Its gap is the template itself, and median and mean agree.
SERVICES = {
    "ADHD Assessment":   {"template": 90,  "typical": 85,  "spread": 12,
                          "short_tail": 0.01, "long_tail": 0.02},
    "ADHD Follow-up":    {"template": 30,  "typical": 28,  "spread": 6,
                          "short_tail": 0.01, "long_tail": 0.02},
    "Autism Assessment": {"template": 120, "typical": 112, "spread": 14,
                          "short_tail": 0.01, "long_tail": 0.14},
    "Titration Review":  {"template": 60,  "typical": 30,  "spread": 7,
                          "short_tail": 0.00, "long_tail": 0.00},
    "Therapy Session":   {"template": 60,  "typical": 56,  "spread": 7,
                          "short_tail": 0.13, "long_tail": 0.01},
    "Medication Review": {"template": 30,  "typical": 26,  "spread": 7,
                          "short_tail": 0.01, "long_tail": 0.02},
}

CONTRACT_TYPES = ["Employed", "Associate", "Sessional"]


def working_slots(day: date):
    """09:00 to 17:00 in SLOT_MINUTES blocks."""
    start = datetime.combine(day, datetime.min.time()) + timedelta(hours=9)
    return [start + timedelta(minutes=SLOT_MINUTES * i) for i in range(16)]


def main() -> None:
    rng = random.Random(RANDOM_SEED)
    OUT.mkdir(exist_ok=True)

    clinicians = []
    for i in range(1, 41):
        clinicians.append({
            "clinician_id": f"CLN-{i:03d}",
            "contract_type": rng.choice(CONTRACT_TYPES),
            # how much of their offered diary tends to get booked
            "fill_rate": round(rng.uniform(0.45, 0.95), 3),
            # how many days a week they open a diary at all
            "days_per_week": rng.choice([2, 3, 3, 4, 5, 5]),
            "services": rng.sample(list(SERVICES), k=rng.choice([1, 2, 2, 3])),
        })

    availability_rows = []   # one row per slot, booked or not
    appointment_rows = []    # one row per appointment
    appt_seq = 0

    for week in range(WEEKS):
        monday = START + timedelta(weeks=week)
        for c in clinicians:
            days = rng.sample(range(5), k=c["days_per_week"])
            for d in sorted(days):
                day = monday + timedelta(days=d)
                slots = working_slots(day)
                idx = 0
                while idx < len(slots):
                    # Decide whether this slot gets booked at all.
                    if rng.random() > c["fill_rate"]:
                        availability_rows.append({
                            "clinician_id": c["clinician_id"],
                            "slot_start": slots[idx].isoformat(sep=" "),
                            "slot_minutes": SLOT_MINUTES,
                            "appointment_id": "",
                            "appointment_length_mins": "",
                        })
                        idx += 1
                        continue

                    service = rng.choice(c["services"])
                    spec = SERVICES[service]
                    template = spec["template"]
                    slots_needed = max(1, template // SLOT_MINUTES)

                    # Some appointments are blocked out longer than the template,
                    # for complex cases or an interpreter. This is what makes
                    # booked length vary WITHIN a service, and it is the reason
                    # the grain of the average matters.
                    if rng.random() < 0.18:
                        slots_needed += 1
                        template += SLOT_MINUTES

                    if idx + slots_needed > len(slots):
                        # not enough room left in the day; leave the rest empty
                        for j in range(idx, len(slots)):
                            availability_rows.append({
                                "clinician_id": c["clinician_id"],
                                "slot_start": slots[j].isoformat(sep=" "),
                                "slot_minutes": SLOT_MINUTES,
                                "appointment_id": "",
                                "appointment_length_mins": "",
                            })
                        break

                    appt_seq += 1
                    appt_id = f"APPT-{appt_seq:06d}"

                    # The booked length recorded against the appointment.
                    booked_length = template

                    # What actually happened.
                    status = "Attended"
                    r = rng.random()
                    if r < 0.14:
                        status = "Cancelled"
                    elif r < 0.18:
                        status = "Did not attend"

                    if status == "Attended":
                        # delivered length follows the service, not the booking
                        tail = rng.random()
                        if tail < spec["short_tail"]:
                            # patient leaves early, or the session collapses
                            actual = rng.randint(8, max(9, spec["typical"] // 3))
                        elif tail < spec["short_tail"] + spec["long_tail"]:
                            actual = int(spec["typical"] * rng.uniform(1.3, 1.9))
                        else:
                            actual = max(
                                5,
                                int(rng.gauss(spec["typical"], spec["spread"])),
                            )
                    else:
                        actual = ""

                    appointment_rows.append({
                        "appointment_id": appt_id,
                        "clinician_id": c["clinician_id"],
                        "service": service,
                        "appointment_date": day.isoformat(),
                        "status": status,
                        "booked_length_mins": booked_length,
                        "actual_length_mins": actual,
                    })

                    # THE TRAP: booked_length is written onto every slot the
                    # appointment occupies, not divided between them.
                    for j in range(slots_needed):
                        availability_rows.append({
                            "clinician_id": c["clinician_id"],
                            "slot_start": slots[idx + j].isoformat(sep=" "),
                            "slot_minutes": SLOT_MINUTES,
                            "appointment_id": appt_id,
                            "appointment_length_mins": booked_length,
                        })

                    idx += slots_needed

    _write(OUT / "clinician.csv", clinicians,
           ["clinician_id", "contract_type", "fill_rate", "days_per_week"])
    _write(OUT / "availability.csv", availability_rows,
           ["clinician_id", "slot_start", "slot_minutes",
            "appointment_id", "appointment_length_mins"])
    _write(OUT / "appointment.csv", appointment_rows,
           ["appointment_id", "clinician_id", "service", "appointment_date",
            "status", "booked_length_mins", "actual_length_mins"])

    print(f"clinicians   {len(clinicians):>8,}")
    print(f"slots        {len(availability_rows):>8,}")
    print(f"appointments {len(appointment_rows):>8,}")


def _write(path: Path, rows: list, fields: list) -> None:
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
