# GeoResilience-AI Thailand: updated plan

This revises `ait-undp-flood-geoai-plan.pdf` against the *AI4SDGs LaunchPad @ AIT, Pitch for Impact*
guideline. The main changes: Thailand-first scope, a production web stack (Next.js + FastAPI + PostGIS)
instead of Streamlit, OlmoEarth embeddings with a trained U-Net head, a risk index alongside impact,
and human-approved alerts.

## 1. Guideline compliance checklist

| Guideline requirement | How this project meets it | Status |
|---|---|---|
| ≤ 3 team members, AIT affiliation, roles, contact | Technical lead (ML/SAR), Domain/impact lead (DRR/SDG), Product/pitch lead (web + deck) | Team to fill in |
| Youth-led (founder 18–35) | State qualifying founder's age on slide 1 | Team to fill in |
| Asia-Pacific, priority country | Thailand: Hat Yai (Songkhla), Ayutthaya–Pathum Thani, Mae Sai | Done |
| AI is fundamental | Flood extent comes from an OlmoEarth foundation model + trained segmentation head; without the AI there is no map | Done |
| Beyond an idea: working prototype | End-to-end app running on real Sentinel-1 data (see section 3) | Done (prototype) |
| Thematic area | Disaster risk reduction (primary), Climate adaptation & resilience (secondary) | Done |
| ≤ 8 slides incl. title/references, `.pptx` | `TeamName_GeoResilienceAI_AI4SDGs.pptx` | To build (3–8 Dec) |
| Distinguish completed vs planned work | Section 3 vs section 5 below; mirror on slides 4 and 7 | Done in this doc |
| Cite data/images/tools on the slide | Source lines under every map/chart (see section 6) | To apply on slides |

## 2. Thematic fit and SDGs

* **Theme:** Disaster risk reduction (preparedness, response coordination, community resilience),
  with climate-adaptation early warning.
* **SDG 11.5:** reduce people affected and economic losses from disasters (indicator 11.5.1/11.5.2).
* **SDG 13.1:** strengthen resilience and adaptive capacity to climate hazards (13.1.1/13.1.3).
* **Sendai Framework** Priority 1 (understanding risk) and Priority 4 (preparedness for response).

## 3. What is built (prototype evidence for slide 4)

| Component | Implementation | Evidence |
|---|---|---|
| Satellite ingestion | Sentinel-1 via Planetary Computer STAC; RTC + **GRD fast path** (own calibration + GCP geocoding) | `ml/floodml/sardata.py` |
| Foundation model | **OlmoEarth v1.1 Nano** (Ai2), frozen; 128-d embedding per 40 m patch | `ml/floodml/embed.py` |
| Classifier head | **EmbUNet** (U-Net decoder + SAR skips) and linear probe (ablation) trained on Sen1Floods11 | `ml/scripts/train_head.py`, `ml/checkpoints/*_metrics.json` |
| Physics / XAI | Water now ∧ ¬water in baseline ∧ ¬JRC permanent ∧ Δσ⁰ < −3 dB ∧ slope < 5° | `ml/floodml/pipeline.py`, Evidence tab |
| Impact | PostGIS: buildings (Overture), WorldPop 2025 area-weighted, roads, health/schools per district | `backend/sql/002_functions.sql::compute_impact` |
| Risk | INFORM-style H·E·V index on 500 m hexagons + district ranking | `compute_risk` |
| Near-real-time | Hourly STAC poller + PostGIS job queue (SKIP LOCKED) | `ml/floodml/worker.py` |
| Alerts | Thai/English templates, officer approval logged | `backend/app/services/alerts.py`, Alerts tab |
| Web app | Next.js 16 + shadcn/ui + MapLibre; FastAPI; vector tiles from PostGIS | `frontend/`, `backend/` |

Results from real runs are recorded in `docs/RESULTS.md`.

## 4. User journey (slide 3)

1. A new Sentinel-1 pass over Hat Yai lands in the catalogue; the worker picks it up within an hour.
2. About 5–10 minutes later the dashboard shows the new flood extent, flagged high or medium confidence.
3. The provincial DDPM duty officer opens **Impact**: people exposed, buildings, roads cut, clinics affected, by district.
4. **Risk** ranks districts and 500 m cells to direct boats, pumps and evacuation.
5. **Alerts** drafts Thai/English messages per district; the officer edits or approves, then copies them to LINE, SMS or radio.
6. **Evidence** shows why each area was flagged: which pass, which baseline, and how much the physics check rejected.

## 5. Roadmap (slide 7): planned, not yet built

| When | Milestone |
|---|---|
| 3–8 Dec 2026 | Submit 8-slide deck + demo link / video |
| 9–14 Dec | Validate Hat Yai 2025 and Chao Phraya results against GISTDA flood maps; report IoU per event |
| 15 Dec | Final pitch at AIT |
| 16–31 Dec | UNDP regional application: 2-min demo video, add TH/EN voice alerts (TTS), fine-tune head on Thai events |
| Jan–Jun 2027 | Pilot with one provincial DDPM office (Songkhla); LINE Messaging API delivery; socio-economic vulnerability (NSO/TPMAP) |
| 2027 | Extend to Malaysia/Indonesia AOIs; add Sentinel-2 when cloud-free; IoT water-level fusion |

**Indicative budget (pilot, 6 months):** cloud compute (CPU worker + small GPU for fine-tuning) USD 1.5k;
storage/DB hosting USD 0.6k; field validation with DDPM/GISTDA (travel, ground photos) USD 1.5k;
user testing and translation USD 0.8k; contingency USD 0.6k. Total ≈ USD 5k (matches a UNDP Pilot Award).

## 6. Responsible AI & inclusion (slide 5)

* **Human oversight:** decision support only; alerts stay drafts until a named officer approves.
* **Explainability:** physics check + Evidence tab; every product records its satellite pass, baseline dates and model version.
* **Bias & failure modes stated openly:** under-detection in dense urban areas (double bounce), domain shift (trained
  outside Thailand), paddy seasonality, 6-day revisit gaps. See `/methods`.
* **Privacy:** only open, aggregate data. No personal data, phone tracking or individual addresses.
* **Inclusion:** Thai first, in plain language; alerts name older people, children, patients and people with
  disabilities; text works for SMS, LINE and radio. Voice (TTS) is planned.
* **Data security:** read-only public API for maps; review actions should sit behind agency login (planned).

## 7. Impact measurement (slide 6)

| Indicator | Baseline | Target | How measured |
|---|---|---|---|
| Time from satellite pass to impact map | 24–48 h (manual) | < 1 h after data availability | `metrics.timing` per run |
| Flood-map accuracy | n/a | IoU ≥ 0.6 vs GISTDA maps on 3 Thai events | validation notebook (planned) |
| Districts with an impact estimate per event | ad-hoc | 100% of AOI districts | `impact_admin` rows |
| Alerts approved within 2 h of map | n/a | ≥ 80% during pilot | `alerts.reviewed_at` |
| User satisfaction (DDPM officers) | n/a | ≥ 4/5 in pilot survey | survey |

## 8. Slide plan (8 slides max)

1. **Project & team:** title, theme (DRR), SDG 11.5 / 13.1, 3 members + roles + AIT affiliation, contact, founder age.
2. **Problem & users:** monsoon floods in Thailand (Hat Yai Nov 2025, Chao Phraya 2024, Mae Sai 2024); clouds blind
   optical satellites; responders get maps late and without "who is affected". Users: DDPM provincial offices, local
   government, community leaders.
3. **Solution & AI role:** pipeline graphic (section 4); why AI: the foundation model detects water where thresholds fail
   (test IoU vs Otsu); risk index and alerts.
4. **Prototype & validation:** dashboard screenshot on a real event + Evidence panel; Sen1Floods11 metrics; mark the
   Thai ground-truth validation as an untested assumption.
5. **Responsible AI & inclusion:** section 6.
6. **Impact & measurement:** section 7.
7. **Implementation & sustainability:** roadmap, partners (DDPM, GISTDA, Songkhla Province, AIT), budget, open-source
   and low-cost operation (CPU-capable model).
8. **Team readiness & next steps:** skills matrix, availability for the online programme, support needed (compute
   credits, DDPM/GISTDA data access, mentoring).
