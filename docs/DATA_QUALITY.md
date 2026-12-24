# Fractional readings in the Bishkek embassy PM2.5 archive

**Finding.** Between 2023-03-16 and 2025-01-16 about a third of the archived hourly
PM2.5 values for the US Embassy Bishkek monitor are not usable measurements.
They are easy to recognise: they are not whole numbers.

Ten consecutive hours from 2024-01-10 (UTC), µg/m³:

| 10:00 | 11:00 | 12:00 | 13:00 | 14:00 | 15:00 | 16:00 | 17:00 | 18:00 | 19:00 |
|---|---|---|---|---|---|---|---|---|---|
| 51 | **0.6** | 97 | **0.9** | 71 | **2.6** | 63 | 101 | **1.3** | 55 |

## Evidence

1. There are no fractional values in 2019–2022. In 2023 and 2024 they are 38% and 34%.
2. A real reading follows its neighbours. These do not. From 2023-07 to 2024-12:

| Mean of the two neighbouring hours | Median whole-number reading | Median fractional reading |
|---|---|---|
| 3–6 | 5 | 1.2 |
| 10–20 | 15 | 1.1 |
| 35–55 | 41 | 0.9 |
| over 100 | 133.5 | 1.2 |

3. The same values are in AirNow's original hourly files, so OpenAQ copied them
   faithfully. The problem is upstream of both.

We do not know the cause. A few fractional values may be genuine.

## Effect

Leaving them in makes the air look much cleaner than it was. The January 2024 mean
is 29 µg/m³ with them and 40 µg/m³ without.

## What this project does

`clean_pm` in `bishkek_air/features.py` treats fractional values as missing. It also
removes the -999 missing-data code and sets small negative noise to zero.

The monitor has two feeds in OpenAQ (locations 8827 and 8225). In some months the
second is labelled one hour later. `merge_feeds` measures that offset for each month
and uses the second feed only where at least 90% of the overlapping hours match.
