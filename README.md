# Voice recorder

A phone app (installable web app) for recording short speech clips with their text, to fine-tune a personal Tagalog speech-recognition model (Whisper).

App: https://liamtnelson-stack.github.io/Voice-recorder/ (Android: "Install app"; iPhone: Share → Add to Home Screen)

- **Speak**: what he uses day to day. A board of phrases to tap (shown big and read aloud), and once his model is connected, a Talk button that turns his speech into text. Family confirm or fix each result, which becomes new training data.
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

## Training his model

Open the notebook in Colab: https://colab.research.google.com/github/liamtnelson-stack/Voice-recorder/blob/main/training/train_whisper.ipynb

It downloads every good take, holds 10% back as a test, scores the base model, fine-tunes it on his voice (`BuzzASR/filipino`, a Filipino-tuned Whisper large-v3, on an A100; or `openai/whisper-small` on a free T4), scores it again on the same held-back clips, and saves the model to Google Drive (and optionally to a private Hugging Face repo). The Supabase **secret** key goes in Colab's Secrets panel only.

## Natural Filipino voice (Speak tab)

The Speak tab reads phrases aloud with Google's Filipino text-to-speech instead of the phone's own voice. Each phrase is generated once by the `tts` function, saved in the private `voice` bucket, and kept on each phone for offline use.

1. Google Cloud: enable the **Cloud Text-to-Speech API** (needs billing turned on; the monthly free allowance covers this) and create an API key restricted to that API.
2. Supabase SQL Editor: run `supabase/voice_setup.sql`.
3. Supabase → Edge Functions: deploy `supabase/functions/tts/index.ts` as `tts`, and add the secret `GOOGLE_TTS_KEY`.
4. Set `tts: true` in `config.js` (optionally `voice: 'fil-PH-…'` to pick a specific voice).

## Connecting the model to Speak mode (after training)

1. Host the trained model on a private endpoint (e.g. a Hugging Face Inference Endpoint for automatic speech recognition, scale-to-zero).
2. Supabase → Edge Functions: deploy `supabase/functions/transcribe/index.ts` as `transcribe`, with secrets `ASR_URL` (endpoint URL) and `ASR_TOKEN` (its token). The function checks the caller is a family member before using the model.
3. Set `speak: true` in `config.js`.
