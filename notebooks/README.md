# Notebooks

## GeoResilience_flood_run_colab.ipynb

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Kamalh27/georesilience-ai-thailand/blob/main/notebooks/GeoResilience_flood_run_colab.ipynb)

Colab link: https://colab.research.google.com/github/Kamalh27/georesilience-ai-thailand/blob/main/notebooks/GeoResilience_flood_run_colab.ipynb

Maps a real flood from Sentinel-1 radar and shows who and what is affected. Runs fully on Google Colab, nothing to install.

**How to run:** click the button above (or the Colab link), then click **Runtime > Run all**. It takes about 30 to 60 minutes. A T4 GPU makes it faster.

**Result:**
- flooded area, people, buildings, roads, clinics and schools affected
- a table of districts ranked by risk
- a flood map and the radar images
- a zip with all results to download

**Another flood:** change `AOI`, `DATE` and `EVENT` in the first cell of [the notebook](GeoResilience_flood_run_colab.ipynb) (e.g. `chao-phraya`, `2024-10-17`).

**Good to know:**
- Pip shows some dependency warnings. They are harmless.
- Colab deletes everything when the session ends, so download the zip.
- The web dashboard does not run on Colab. See the [Quick start in the main README](../README.md#quick-start-local-macos--linux).
