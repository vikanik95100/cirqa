# Cirqa — my recovery app

A personal Oura-style view of my Garmin Cirqa band data, installed on the
iPhone as a home-screen web app.

## How it works

- **GitHub Actions** (`.github/workflows/update.yml`) runs every hour from
  05:15 to 11:15 and at 20:15 (Kyiv time). It logs into Garmin with saved
  tokens, downloads new days, computes recovery / strain / tips
  (`pipeline/model.py`) and publishes the app to GitHub Pages.
- **Everything in this public repo is encrypted** with AES-256-GCM:
  `state/garmin.enc` (Garmin tokens), `state/history.enc` (daily records),
  and the published `data.enc`. The master key is the `CIRQA_KEY` secret
  (and `~/.cirqa-key` on the Mac). The iPhone holds only the derived data key,
  passed once in the private link after `#k=`. That part of a URL is never
  sent to any server.
- **The app** is `site/index.html`: it opens `data.enc` in the browser with that
  key. It works offline with the last data it loaded.

## Setup (once)

1. `.venv/bin/python login.py` logs into Garmin and saves tokens in `~/.garminconnect`.
2. `.venv/bin/python -m pipeline.seal_tokens <github-user>` creates the key,
   encrypts the tokens and prints the secret and the private link.
3. GitHub → Settings → Secrets and variables → Actions → `CIRQA_KEY`.
4. GitHub → Settings → Pages → Source: **GitHub Actions**.
5. Actions → Update Cirqa data → Run workflow.
6. On the iPhone, open the private link in Safari → Share → Add to Home Screen.

## If Garmin logs me out

Repeat steps 1–2, commit `state/garmin.enc`, push. The key stays the same,
so the iPhone keeps working.

## Local checks

    .venv/bin/python fetch.py 7                                # raw Garmin answers → data/raw (git-ignored)
    .venv/bin/python -m pipeline.run --from-raw data/raw --preview   # rebuild without calling Garmin
