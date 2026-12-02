------- Slots held per appointment, so a multi-slot appointment can be divided rather than counted whole on every slot
DROP VIEW IF EXISTS spread;
CREATE VIEW spread AS
SELECT appointment_id,
       COUNT(*)                      AS slots_held,
       SUM(slot_minutes)             AS slot_minutes_held
FROM availability
WHERE appointment_id <> ''
GROUP BY appointment_id;


------- The naive reading: average booked length taken straight off the slot table, which counts a two-slot appointment twice
DROP VIEW IF EXISTS q1_naive_average;
CREATE VIEW q1_naive_average AS
SELECT ap.service,
       COUNT(*)                                      AS rows_counted,
       ROUND(AVG(av.appointment_length_mins), 1)     AS avg_booked_mins_naive
FROM availability av
JOIN appointment ap ON ap.appointment_id = av.appointment_id
WHERE av.appointment_id <> ''
GROUP BY ap.service;


------- The same measure at appointment grain, which is the only grain on which an average of appointments is meaningful
DROP VIEW IF EXISTS q2_true_average;
CREATE VIEW q2_true_average AS
SELECT ap.service,
       COUNT(*)                                      AS appointments,
       ROUND(AVG(ap.booked_length_mins), 1)          AS avg_booked_mins_true
FROM appointment ap
GROUP BY ap.service;


------- Naive against true, with the size of the error, which is driven entirely by how many slots each appointment occupies
DROP VIEW IF EXISTS q3_error;
CREATE VIEW q3_error AS
SELECT n.service,
       n.avg_booked_mins_naive,
       t.avg_booked_mins_true,
       ROUND(n.avg_booked_mins_naive - t.avg_booked_mins_true, 1)                      AS overstatement_mins,
       ROUND(100.0 * (n.avg_booked_mins_naive - t.avg_booked_mins_true)
             / t.avg_booked_mins_true, 1)                                              AS overstatement_pct
FROM q1_naive_average n
JOIN q2_true_average  t ON t.service = n.service

UNION ALL

------- The same comparison with no service split, where the mix of short and long appointments makes the error much larger
SELECT 'ALL SERVICES',
       x.naive,
       x.true_,
       ROUND(x.naive - x.true_, 1),
       ROUND(100.0 * (x.naive - x.true_) / x.true_, 1)
FROM (
    SELECT (SELECT ROUND(AVG(av.appointment_length_mins), 1)
              FROM availability av WHERE av.appointment_id <> '')  AS naive,
           (SELECT ROUND(AVG(booked_length_mins), 1)
              FROM appointment)                                     AS true_
) x
ORDER BY overstatement_pct DESC;


------- Apportioned booked time, which is safe to sum at slot grain because the parts add back to the whole
DROP VIEW IF EXISTS apportioned;
CREATE VIEW apportioned AS
SELECT av.clinician_id,
       substr(av.slot_start, 1, 7)                                   AS month,
       av.appointment_id,
       ap.service,
       ap.status,
       av.slot_minutes                                               AS slot_minutes,
       CAST(av.appointment_length_mins AS REAL) / s.slots_held       AS booked_minutes_apportioned
FROM availability av
JOIN appointment ap ON ap.appointment_id = av.appointment_id
JOIN spread s       ON s.appointment_id  = av.appointment_id
WHERE av.appointment_id <> '';


------- Median beside average on delivered length, because the two separate a template that is wrong from appointments that occasionally overrun
DROP VIEW IF EXISTS q4_median_and_average;
CREATE VIEW q4_median_and_average AS
WITH ranked AS (
    SELECT service,
           actual_length_mins,
           ROW_NUMBER() OVER (PARTITION BY service ORDER BY actual_length_mins) AS rn,
           COUNT(*)    OVER (PARTITION BY service)                              AS n
    FROM appointment
    WHERE status = 'Attended' AND actual_length_mins IS NOT NULL
),
med AS (
    SELECT service, ROUND(AVG(actual_length_mins), 1) AS median_actual_mins
    FROM ranked
    WHERE rn IN ((n + 1) / 2, (n + 2) / 2)
    GROUP BY service
)
SELECT a.service,
       COUNT(*)                                        AS attended,
       ROUND(AVG(a.booked_length_mins), 1)             AS booked_mins,
       m.median_actual_mins,
       ROUND(AVG(a.actual_length_mins), 1)             AS mean_actual_mins,
       ROUND(m.median_actual_mins - AVG(a.actual_length_mins), 1)
                                                       AS median_minus_mean,
       ROUND(100.0 * m.median_actual_mins / AVG(a.booked_length_mins), 1)
                                                       AS median_pct_of_booked
FROM appointment a
JOIN med m ON m.service = a.service
WHERE a.status = 'Attended' AND a.actual_length_mins IS NOT NULL
GROUP BY a.service
ORDER BY median_pct_of_booked;


------- Utilisation three ways by month, because offered, booked and delivered answer three different questions and are routinely confused
DROP VIEW IF EXISTS q5_utilisation;
CREATE VIEW q5_utilisation AS
WITH offered AS (
    SELECT substr(slot_start, 1, 7) AS month,
           SUM(slot_minutes) / 60.0 AS hours_offered
    FROM availability
    GROUP BY 1
),
booked AS (
    SELECT month, SUM(booked_minutes_apportioned) / 60.0 AS hours_booked
    FROM apportioned
    GROUP BY 1
),
kept AS (
    SELECT month, SUM(booked_minutes_apportioned) / 60.0 AS hours_kept
    FROM apportioned
    WHERE status = 'Attended'
    GROUP BY 1
),
delivered AS (
    SELECT substr(av.slot_start, 1, 7) AS month,
           SUM(CAST(ap.actual_length_mins AS REAL) / s.slots_held) / 60.0 AS hours_delivered
    FROM availability av
    JOIN appointment ap ON ap.appointment_id = av.appointment_id
    JOIN spread s       ON s.appointment_id  = av.appointment_id
    WHERE av.appointment_id <> ''
      AND ap.status = 'Attended'
      AND ap.actual_length_mins IS NOT NULL
    GROUP BY 1
)
SELECT o.month,
       ROUND(o.hours_offered, 0)                                      AS hours_offered,
       ROUND(b.hours_booked, 0)                                       AS hours_booked,
       ROUND(k.hours_kept, 0)                                         AS hours_kept,
       ROUND(d.hours_delivered, 0)                                    AS hours_delivered,
       ROUND(100.0 * b.hours_booked / o.hours_offered, 1)             AS pct_booked,
       ROUND(100.0 * k.hours_kept   / o.hours_offered, 1)             AS pct_kept,
       ROUND(100.0 * d.hours_delivered / o.hours_offered, 1)          AS pct_delivered
FROM offered o
JOIN booked    b ON b.month = o.month
JOIN kept      k ON k.month = o.month
JOIN delivered d ON d.month = o.month
ORDER BY o.month;


------- Where the diary time goes in total, splitting time never booked from time booked and then lost
DROP VIEW IF EXISTS q6_where_time_goes;
CREATE VIEW q6_where_time_goes AS
WITH totals AS (
    SELECT (SELECT SUM(slot_minutes) / 60.0 FROM availability)                       AS offered,
           (SELECT SUM(slot_minutes) / 60.0 FROM availability
             WHERE appointment_id = '')                                              AS never_booked,
           (SELECT SUM(booked_minutes_apportioned) / 60.0 FROM apportioned
             WHERE status <> 'Attended')                                             AS booked_then_lost,
           (SELECT SUM(booked_minutes_apportioned) / 60.0 FROM apportioned
             WHERE status = 'Attended')                                              AS booked_and_kept,
           (SELECT SUM(CAST(ap.actual_length_mins AS REAL) / s.slots_held) / 60.0
              FROM availability av
              JOIN appointment ap ON ap.appointment_id = av.appointment_id
              JOIN spread s       ON s.appointment_id  = av.appointment_id
             WHERE av.appointment_id <> '' AND ap.status = 'Attended'
               AND ap.actual_length_mins IS NOT NULL)                                      AS delivered
)
SELECT ROUND(offered, 0)                        AS hours_offered,
       ROUND(never_booked, 0)                   AS hours_never_booked,
       ROUND(booked_then_lost, 0)               AS hours_booked_then_lost,
       ROUND(booked_and_kept - delivered, 0)    AS hours_booked_not_used,
       ROUND(delivered, 0)                      AS hours_delivered
FROM totals;
