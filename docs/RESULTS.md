# GeoResilience-AI Thailand: prototype results

All numbers on this page come from the working prototype in this repository, run on a laptop (Apple M-series, MPS). The page lists what was measured, how, and what the numbers do **not** show. Status as of 5 Dec 2026.

## 1. Water segmentation model

Frozen **OlmoEarth v1.1 nano** encoder (Ai2) on Sentinel-1 VV+VH, giving 128-d tokens every 40 m. Two heads were trained on top of the embeddings, using the Sen1Floods11 hand-labelled chips (446 chips). Bolivia is a country held out of training.

| Water IoU | Validation | Test | Bolivia (held out) |
|---|---|---|---|
| **OlmoEarth + EmbUNet** (1.2 M params, 10 m output) | **0.646** | **0.653** | **0.713** |
| OlmoEarth + linear probe (129 params, 40 m) | 0.527 | 0.574 | 0.693 |
| Otsu threshold on VV, per chip (classic baseline) | 0.283 | 0.311 | 0.562 |

- EmbUNet test scores: F1 0.790, precision 0.744, recall 0.843. Training: 40 epochs, about 12.5 min on a laptop GPU (MPS).
- Even a linear probe on the frozen embeddings beats the threshold baseline. The U-Net decoder adds about 8 IoU points on test, mostly by recovering 10 m detail at edges.
- Source files: `ml/checkpoints/*_metrics.json`, shown in the dashboard's Evidence tab.

## 2. Case study: Hat Yai, Songkhla, November 2025 flood

| Item | Value |
|---|---|
| Post-event pass | Sentinel-1A RTC, 24 Nov 2025 06:03 ICT, descending, relative orbit 164 |
| Dry baseline | median of 6 same-orbit passes, 19 Aug – 18 Oct 2025 |
| Grid | UTM 47N, 10 m, about 39 × 39 km |
| **New flood water (open)** | **25.3 km²** (17.0 km² high confidence) across 7 districts |
| People exposed (WorldPop 2025, area-weighted) | about 2,200 |
| Buildings affected (Overture footprints) | 422 of 305,510 |
| Roads flooded (Overture) | 44.8 km |
| Health facilities / schools within 25 m | 0 / 1 |
| **Possible urban flooding (low confidence)** | **17.9 km²**, about 37,300 buildings, about 147,000 people |
| Risk grid (500 m hexagons) | 2,208 cells; 22 rated *high*, covering about 64,800 people |
| Top-ranked districts (population-weighted risk) | Khlong Hoi Khong, Hat Yai, Bang Klam |
| Processing time | 134 s from cached scenes (936 s on first run, mostly download) |

**Physics check, i.e. why the map can be trusted, or not:**

- The model proposed 45.1 km² of new water.
  - 18.7 km² were rejected: 14.7 km² showed no backscatter drop (Δσ⁰ ≥ −3 dB) and 6.0 km² were on slopes > 5°.
  - 124.5 km² of permanent water (mainly Songkhla Lake) was excluded.
- Inside accepted flood polygons, mean Δσ⁰ is −5.7 dB and mean water probability is 0.78. 63% of the model's new-water pixels also passed the independent physics test.

**Urban double bounce.** The open-water map alone misses the flooded centre of Hat Yai. Water between buildings *raises* radar backscatter, so the prototype flags built-up areas with a strong rise (Δσ⁰ > +3 dB in more than 30% of a roughly 110 m window) as a separate, low-confidence class.

- Against a dry control pass, the same rule flags 17.9 km² on the flood date vs 3.1 km² when dry, a ratio of about 5.8 : 1.
- Of built-up pixels, 22.4% showed a rise on the flood date vs 7.8% on the control.
- This class is reported separately and kept out of the headline totals.

## 3. Case study: Chao Phraya (Ayutthaya / Pathum Thani), October 2024

| Item | Value |
|---|---|
| Post-event pass | Sentinel-1A RTC, 17 Oct 2024 06:09 ICT, relative orbit 62 |
| Grid | UTM 47N, 10 m, about 33 × 55 km (Ayutthaya, Pathum Thani, Nonthaburi, northern Bangkok) |
| **New flood water (open)** | **224.9 km²** (178.6 km² high confidence) across 21 districts |
| People exposed | about 16,900 of 2.5 million in the area |
| Buildings affected | 3,026 of 675,170 |
| Roads flooded | 283.8 km |
| Health facilities / schools within 25 m | 9 / 8 |
| Possible urban flooding (low confidence) | 0.6 km² |
| Risk grid | 2,880 cells; 168 rated *high* or above, covering about 73,200 people |
| Largest flooded districts | Bang Sai (57.9 km²), Bang Ban (50.7), Sena (27.9), Bang Pa-In (24.4) |
| Top-ranked districts by risk | Phak Hai, Sena, Pak Kret |
| Processing time | 488 s from cached scenes (645 s on first run) |

**Physics check:**

- The model proposed 317.6 km² of new water.
  - 91.0 km² were rejected: 85.1 km² showed no backscatter drop and 5.9 km² were on slopes.
  - 58.1 km² was already water in the baseline, and 18.2 km² is permanent river and ponds.
- Physics agreement is 0.63. Mean Δσ⁰ inside flood is −6.0 dB.

**What this shows:**

- The same pipeline runs, unchanged, on a riverine flood in flat paddy land, where the challenge is the opposite of Hat Yai: little urban signal, large open water.
- Risk ranks districts differently from flooded area. Pak Kret has under 1 km² of flood but ranks third, because the flood sits next to dense population.
- Most of the mapped area in Bang Sai and Bang Ban is likely the government's *kaem ling* retention fields, flooded on purpose to protect Bangkok (see limitations).

## 4. Near-real-time operation

The worker (`python -m floodml.worker forever`) polls Planetary Computer every 60 minutes. For each active area it queues one run per new pass. It prefers the GRD fast path when the terrain-corrected RTC product is not yet published. On 5 Dec 2026 a single poll found five new passes, and all five were processed without manual steps:

| Run | Area | Pass (UTC) | Product · orbit | New water | Physics agreement | Geolocation fix | Correlation with baseline (before → after) | Processing |
|---|---|---|---|---|---|---|---|---|
| 8 | Chao Phraya | 24 Nov 23:08 | GRD · 62 desc | 156.6 km² | 0.49 | 65 m | 0.49 → 0.78 | 595 s |
| 5 | Hat Yai | 25 Nov 23:02 | GRD · 164 desc | 1.4 km² | 0.38 | 83 m | 0.25 → 0.59 | 294 s |
| 7 | Chao Phraya | 26 Nov 11:28 | GRD · 172 asc | 164.5 km² | 0.51 | 57 m | 0.51 → 0.79 | 651 s |
| 6 | Chao Phraya | 30 Nov 23:08 | GRD · 62 desc | 143.0 km² | 0.51 | 50 m | 0.52 → 0.75 | 660 s |
| 4 | Hat Yai | 1 Dec 11:34 | GRD · 70 asc | 1.2 km² | 0.35 | 106 m | 0.27 → 0.66 | 81 s |

Processing times exclude the first download of baseline scenes. Those are cached after the first run.

**Why the GRD fast path matters.** On 5 Dec 2026 the catalogue held GRD scenes up to 1 Dec (3.5 days old). The terrain-corrected RTC product stopped at 19 Nov (16 days old). With RTC alone, none of the five passes above could have been mapped yet.

- The prototype calibrates GRD itself (σ⁰ from the annotation LUT), geocodes it from the scene's tie points, and then aligns it to the RTC baseline by sub-pixel phase correlation.
- The fix is a 50–110 m shift that is stable per orbit. For orbit 164 it was (1.7, 8.1) px on 25 Nov 2026 and (1.8, 8.4) px in an earlier test on another date. The sign flips between ascending and descending passes, as expected for a geocoding offset.
- Alignment roughly doubles the correlation with the baseline.
- The remaining σ⁰ vs γ⁰ bias (−0.6 to −1.4 dB) is removed before the change test.

**What the series shows:**

- *Consistency.* Three Chao Phraya passes from two different orbits and look directions, six days apart, give 143–165 km² of new water. That is the stability expected from a real surface signal, not from processing noise.
- *No false alarm.* Hat Yai is quiet in late 2026, and both passes report only 1.2–1.4 km². Physics agreement falls to 0.35–0.38, so the physics gate rejects most of the model's few candidates. This is the intended behaviour when there is no flood.
- *Unverified interpretation.* The latest news reports found, from late September to October 2026, describe rising Chao Phraya levels in Ayutthaya and Pathum Thani. The November 2026 water is plausibly residual flooding plus retention fields, and some may be paddy flooding for the dry-season crop. It has not been checked against GISTDA maps.
- *End-to-end latency today* = satellite publication delay (GRD: hours to about 3 days) + polling interval (≤ 1 h) + processing (2–11 min on a laptop). The "hours since acquisition" shown in the app for these runs (78–240 h) mostly reflects when the worker was first started, not the system's latency.

## 5. Limitations to state on the slides

1. **No Thai ground-truth validation yet.** Model accuracy comes from Sen1Floods11, a global benchmark. The Thai case studies are checked for physical consistency, not against GISTDA or DDPM flood extents. Comparing with GISTDA flood polygons is the first roadmap item.
2. **Urban class is indicative only.** The dry control was a different orbit (geometry differs), and the rule cannot separate flood double-bounce from new construction or moving vehicles. Field checks are needed before acting.
3. **Managed flooding counts as flood.** In the Chao Phraya basin, much of the mapped area is likely designated *kaem ling* retention fields that were deliberately inundated. That is real water, but not necessarily damage.
4. **Exposure, not damage.** People and building counts are people and buildings in or near water. They are not casualties or losses. WorldPop is a modelled 100 m population grid.
5. **Latency is bounded by the satellite.** Sentinel-1 revisits a given area every 6–12 days. The fast GRD path processes a pass within a few hours of acquisition, but cannot map a flood between passes.
6. **Single analyst, laptop-scale.** Timings are from one laptop. Processing a whole country would need a GPU worker and object storage, as costed in `docs/PLAN.md`.

## 6. Data sources

Copernicus Sentinel-1 (ESA), via Microsoft Planetary Computer (RTC and GRD) · OlmoEarth (Ai2, Apache-2.0) · Sen1Floods11 (Cloud to Street / Bonafilia et al. 2020) · Copernicus DEM GLO-30 · JRC Global Surface Water (Pekel et al. 2016) · ESA WorldCover 2021 · WorldPop 2025 constrained 100 m · Overture Maps 2026-11-18.0 (ODbL / CDLA) · geoBoundaries THA ADM1/ADM2.
