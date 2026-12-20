# Voice recorder

A phone app (installable web app) for recording short speech clips with their text, to fine-tune a personal Tagalog speech-recognition model (Whisper).

App: https://liamtnelson-stack.github.io/Voice-recorder/ (Android: "Install app"; iPhone: Share → Add to Home Screen)

- **Record**: a list of phrases. Pick one, tap Record, he speaks, and recording stops by itself after a short silence. The clip is saved and linked to that phrase automatically (with Play / Fix text / Undo), then the app moves on to the next phrase that still needs takes.
- **Free talk**: record natural speech, then type exactly what was said.
- **Phrases**: edit the shared phrase list.
- **More**: family group status, settings, recent recordings (play, mark bad take, delete), backup zip.

## Shared family store (Supabase)

Without setup, recordings stay on each phone. To share across the family:

1. Create a free project at supabase.com (pick the Singapore region).
2. Authentication → Sign In / Providers → turn on **Allow anonymous sign-ins**.
3. SQL Editor → New query → paste `supabase/setup.sql` → Run. The result shows the **family code**. Share it only with family.
4. Project Settings → API: copy the Project URL and the publishable (anon) key into `config.js`.

Each family member opens the app, types their name and the family code once, and everything they record uploads to one place (it queues while offline). Row security means only people who joined with the code can read or write anything.

## Data

- Supabase table `clips` (one row per recording: text, phrase, who recorded, status) + private storage bucket `clips` (16 kHz mono WAV, `<id>.wav`).
- Backup zip: `audio/*.wav` + `metadata.csv` in Hugging Face `audiofolder` format. Skip `status=bad` rows when training.

After changing app files, bump `VERSION` in `sw.js`.
