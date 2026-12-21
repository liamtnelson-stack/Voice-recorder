"""Fine-tune Whisper on one person's speech, using the recordings in the family Supabase store.

Used by train_whisper.ipynb. Everything model-related is imported lazily so the data
and scoring helpers also work on a machine without a GPU.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

import numpy as np
import requests
import soundfile as sf

SR = 16000

# ======================================================================
# Data: read the family store
# ======================================================================

class Store:
    """Minimal read-only client for the Supabase REST + Storage APIs."""

    def __init__(self, url: str, key: str):
        self.url = url.rstrip("/")
        self.key = key.strip()
        self.s = requests.Session()
        self.s.headers["apikey"] = self.key
        if self.key.startswith("eyJ"):  # legacy service_role JWT
            self.s.headers["Authorization"] = "Bearer " + self.key

    def rows(self, table: str, select: str, params: dict | None = None, page: int = 1000) -> list[dict]:
        out: list[dict] = []
        start = 0
        while True:
            r = self.s.get(
                f"{self.url}/rest/v1/{table}",
                params={"select": select, **(params or {})},
                headers={"Range-Unit": "items", "Range": f"{start}-{start + page - 1}"},
                timeout=60,
            )
            if r.status_code >= 400:
                raise RuntimeError(f"Reading {table} failed ({r.status_code}): {r.text[:300]}")
            batch = r.json()
            out.extend(batch)
            if len(batch) < page:
                return out
            start += page

    def download(self, path: str, dest: str) -> None:
        r = self.s.get(f"{self.url}/storage/v1/object/clips/{path}", timeout=120)
        if r.status_code >= 400:
            raise RuntimeError(f"Downloading {path} failed ({r.status_code}): {r.text[:200]}")
        tmp = dest + ".part"
        with open(tmp, "wb") as f:
            f.write(r.content)
        os.replace(tmp, dest)


def fetch_dataset(url: str, key: str, data_dir: str, log=print) -> tuple[list[dict], list[dict]]:
    """Download every good clip (status = ok) and the phrase list. Already-downloaded audio is reused."""
    st = Store(url, key)
    clips = st.rows(
        "clips",
        "id,phrase_id,text,mode,cat,recorder_name,created_at,dur,path,status",
        {"status": "eq.ok", "order": "created_at.asc"},
    )
    phrases = st.rows("phrases", "id,text,cat,active", {"order": "sort.asc"})
    audio_dir = os.path.join(data_dir, "audio")
    os.makedirs(audio_dir, exist_ok=True)
    have = 0
    for i, c in enumerate(clips):
        dest = os.path.join(audio_dir, c["path"])
        if not os.path.exists(dest):
            st.download(c["path"], dest)
        else:
            have += 1
        c["file"] = dest
        if (i + 1) % 100 == 0:
            log(f"  {i + 1}/{len(clips)} clips ready")
    log(f"{len(clips)} good clips ({have} were already downloaded), {len(phrases)} phrases")
    with open(os.path.join(data_dir, "clips.json"), "w") as f:
        json.dump(clips, f, ensure_ascii=False, indent=1)
    return clips, phrases


def load_audio(path: str) -> np.ndarray:
    a, sr = sf.read(path, dtype="float32", always_2d=False)
    if a.ndim > 1:
        a = a.mean(axis=1)
    if sr != SR:  # the app always records 16 kHz; this is only a safety net
        n = int(round(len(a) * SR / sr))
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype("float32")
    return a


def summarize(clips: list[dict]) -> dict:
    mins = sum(float(c.get("dur") or 0) for c in clips) / 60
    by_mode: dict[str, int] = {}
    by_person: dict[str, int] = {}
    for c in clips:
        by_mode[c["mode"]] = by_mode.get(c["mode"], 0) + 1
        by_person[c.get("recorder_name") or "?"] = by_person.get(c.get("recorder_name") or "?", 0) + 1
    return {"clips": len(clips), "minutes": round(mins, 1), "phrases_covered": len({c["phrase_id"] for c in clips if c.get("phrase_id")}),
            "by_mode": by_mode, "by_recorder": by_person}


def split(clips: list[dict], val_frac: float = 0.1, test_frac: float = 0.1, salt: str = "v1") -> tuple[list, list, list]:
    """Stable split by clip id: a clip always lands in the same set, even as more recordings arrive.
    Test clips are never used for training or for picking the best checkpoint."""
    if len(clips) < 40:
        raise ValueError(f"Only {len(clips)} clips: record at least ~200 (about 10 minutes) before training.")
    train, val, test = [], [], []
    for c in clips:
        h = int(hashlib.md5((salt + c["id"]).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        (test if h < test_frac else val if h < test_frac + val_frac else train).append(c)
    return train, val, test

# ======================================================================
# Text and scoring
# ======================================================================

_punct = re.compile(r"[^\w\s']", re.UNICODE)


def normalize(t: str) -> str:
    t = unicodedata.normalize("NFKC", t or "").lower().replace("-", " ")
    t = _punct.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def _lev(a, b) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def error_rate(refs: list[str], hyps: list[str], unit: str = "word") -> float:
    errs = total = 0
    for r, h in zip(refs, hyps):
        r, h = normalize(r), normalize(h)
        rs, hs = (r.split(), h.split()) if unit == "word" else (list(r.replace(" ", "")), list(h.replace(" ", "")))
        errs += _lev(rs, hs)
        total += max(1, len(rs))
    return errs / max(1, total)


def similarity(a: str, b: str) -> float:
    a, b = normalize(a), normalize(b)
    if not a and not b:
        return 1.0
    return 1 - _lev(a, b) / max(len(a), len(b))


def snap(text: str, phrases: list[dict], threshold: float = 0.75) -> tuple[dict | None, float]:
    """Closest known phrase, if it's close enough. The app does the same thing on the phone."""
    best, score = None, 0.0
    for p in phrases:
        s = similarity(text, p["text"])
        if s > score:
            best, score = p, s
    return (best, score) if score >= threshold else (None, score)


def score(clips: list[dict], hyps: list[str], phrases: list[dict]) -> dict:
    refs = [c["text"] for c in clips]
    out: dict[str, Any] = {
        "word_error_rate": round(error_rate(refs, hyps, "word"), 4),
        "char_error_rate": round(error_rate(refs, hyps, "char"), 4),
        "clips": len(clips),
    }
    active = [p for p in phrases if p.get("active", True)]
    pc = [(c, h) for c, h in zip(clips, hyps) if c.get("phrase_id")]
    if pc and active:
        ok = sum(1 for c, h in pc if (snap(h, active)[0] or {}).get("id") == c["phrase_id"])
        out["phrase_accuracy"] = round(ok / len(pc), 4)
    for mode in sorted({c["mode"] for c in clips}):
        idx = [i for i, c in enumerate(clips) if c["mode"] == mode]
        out[f"word_error_rate[{mode}]"] = round(error_rate([refs[i] for i in idx], [hyps[i] for i in idx]), 4)
    return out

# ======================================================================
# Model
# ======================================================================

BASE_MODELS = {
    "large": "BuzzASR/filipino",      # Whisper large-v3 already tuned for Filipino. Needs an A100 (Colab Pro).
    "small": "openai/whisper-small",  # Fits a free Colab T4. Less accurate, but a good first test.
}


def build(model_name: str, language: str = "tagalog"):
    from transformers import WhisperForConditionalGeneration, WhisperProcessor
    processor = WhisperProcessor.from_pretrained(model_name)
    processor.tokenizer.set_prefix_tokens(language=language, task="transcribe")
    model = WhisperForConditionalGeneration.from_pretrained(model_name)
    configure_generation(model, language)
    return processor, model


def configure_generation(model, language: str | None = "tagalog"):
    gc = model.generation_config
    if language and getattr(gc, "lang_to_id", None):
        gc.language = language
        gc.task = "transcribe"
    gc.forced_decoder_ids = None
    model.config.forced_decoder_ids = None
    gc.max_new_tokens = 128


@dataclass
class Collator:
    processor: Any
    decoder_start_token_id: int

    def __call__(self, items: list[dict]) -> dict:
        import torch
        fe = self.processor.feature_extractor
        feats = fe([load_audio(i["file"]) for i in items], sampling_rate=SR, return_tensors="pt").input_features
        tok = self.processor.tokenizer([i["text"] for i in items], padding=True, return_tensors="pt")
        labels = tok.input_ids.masked_fill(tok.attention_mask.ne(1), -100)
        if (labels[:, 0] == self.decoder_start_token_id).all():
            labels = labels[:, 1:]
        return {"input_features": feats.to(torch.float32), "labels": labels}


def transcribe(model, processor, clips: list[dict], batch_size: int = 8, log=print) -> list[str]:
    import torch
    model.eval()
    dev = next(model.parameters()).device
    dtype = next(model.parameters()).dtype
    out: list[str] = []
    for i in range(0, len(clips), batch_size):
        b = clips[i:i + batch_size]
        feats = processor.feature_extractor([load_audio(c["file"]) for c in b], sampling_rate=SR, return_tensors="pt").input_features
        with torch.no_grad():
            ids = model.generate(feats.to(dev, dtype), num_beams=1)
        out.extend(t.strip() for t in processor.batch_decode(ids, skip_special_tokens=True))
        if (i // batch_size) % 10 == 9:
            log(f"  transcribed {min(i + batch_size, len(clips))}/{len(clips)}")
    return out


def train(model, processor, train_set, val_set, out_dir: str, *, epochs: int = 8, lr: float = 1e-5,
          batch_size: int = 8, grad_accum: int = 2, bf16: bool = False, fp16: bool = False,
          gradient_checkpointing: bool = True, freeze_encoder: bool = False, max_steps: int = -1,
          report_to: str = "none"):
    """Fine-tune and keep the checkpoint with the lowest word error rate on the validation clips."""
    from transformers import Seq2SeqTrainer, Seq2SeqTrainingArguments

    if freeze_encoder:
        model.freeze_encoder()
    model.config.use_cache = False
    tok = processor.tokenizer

    def metrics(pred):
        ids = pred.predictions[0] if isinstance(pred.predictions, tuple) else pred.predictions
        lab = np.where(pred.label_ids == -100, tok.pad_token_id, pred.label_ids)
        hyp = tok.batch_decode(ids, skip_special_tokens=True)
        ref = tok.batch_decode(lab, skip_special_tokens=True)
        return {"wer": error_rate(ref, hyp, "word"), "cer": error_rate(ref, hyp, "char")}

    steps_per_epoch = -(-len(train_set) // (batch_size * grad_accum))
    total_steps = max_steps if max_steps > 0 else steps_per_epoch * epochs
    args = Seq2SeqTrainingArguments(
        output_dir=out_dir,
        per_device_train_batch_size=batch_size,
        per_device_eval_batch_size=batch_size,
        gradient_accumulation_steps=grad_accum,
        learning_rate=lr,
        warmup_steps=max(1, int(0.1 * total_steps)),
        num_train_epochs=epochs,
        max_steps=max_steps,
        lr_scheduler_type="linear",
        bf16=bf16,
        fp16=fp16,
        gradient_checkpointing=gradient_checkpointing,
        eval_strategy="epoch",
        save_strategy="epoch",
        save_total_limit=2,
        load_best_model_at_end=True,
        metric_for_best_model="wer",
        greater_is_better=False,
        predict_with_generate=True,
        generation_max_length=128,
        logging_steps=10,
        remove_unused_columns=False,
        dataloader_num_workers=2,
        report_to=report_to,
    )
    trainer = Seq2SeqTrainer(
        model=model,
        args=args,
        train_dataset=train_set,
        eval_dataset=val_set,
        data_collator=Collator(processor, model.config.decoder_start_token_id),
        compute_metrics=metrics,
        processing_class=processor,
    )
    trainer.train()
    model.config.use_cache = True
    return trainer


def save(model, processor, out_dir: str, results: dict) -> None:
    os.makedirs(out_dir, exist_ok=True)
    model.save_pretrained(out_dir, safe_serialization=True)
    processor.save_pretrained(out_dir)
    with open(os.path.join(out_dir, "results.json"), "w") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
