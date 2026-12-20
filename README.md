# Voice recorder

A phone app (installable web app) for recording short speech clips together with their text, to fine-tune a personal Tagalog speech-recognition model (Whisper).

- Open https://liamtnelson-stack.github.io/Voice-recorder/ on the phone, then install it (Android: "Install app"; iPhone: Share → Add to Home Screen).
- **Phrases**: record prompted phrases. **Free talk**: record natural speech and type what was said.
- **Export**: zip of 16 kHz mono WAV clips + `metadata.csv` (Hugging Face `audiofolder` format).

Recordings are stored on the phone until exported. After changing files, bump `VERSION` in `sw.js`.
