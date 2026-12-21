// Supabase Edge Function: tts
// Turns a phrase into natural Filipino speech (Google Cloud Text-to-Speech).
// Each phrase is generated once, saved in the private 'voice' bucket, and served from there after that.
// Only family members (who joined with the family code) can use it.
//
// Secrets (Supabase → Edge Functions → Secrets):
//   GOOGLE_TTS_KEY  a Google Cloud API key restricted to the Text-to-Speech API
//   TTS_VOICE       optional default voice name, e.g. fil-PH-Wavenet-A (blank = Google's default Filipino voice)
//
// POST {"text": "...", "voice": "fil-PH-..."}  → audio/mpeg bytes
// GET  ?voices                                 → the Filipino voices Google offers

import { createClient } from "npm:@supabase/supabase-js@2";

const cors = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
};
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { ...cors, "Content-Type": "application/json" } });

function publishableKey(): string {
  try {
    const keys = JSON.parse(Deno.env.get("SUPABASE_PUBLISHABLE_KEYS") ?? "{}");
    if (keys.default) return keys.default;
  } catch { /* fall through */ }
  return Deno.env.get("SUPABASE_ANON_KEY") ?? "";
}

async function sha256(s: string): Promise<string> {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: cors });

  const sb = createClient(Deno.env.get("SUPABASE_URL")!, publishableKey(), {
    global: { headers: { Authorization: req.headers.get("Authorization") ?? "" } },
    auth: { persistSession: false },
  });
  const { data: member, error: memberErr } = await sb.rpc("is_member");
  if (memberErr || member !== true) return json({ error: "not_member" }, 403);

  const gkey = Deno.env.get("GOOGLE_TTS_KEY");
  if (!gkey) return json({ error: "not_configured" }, 503);

  if (req.method === "GET") {
    const r = await fetch(`https://texttospeech.googleapis.com/v1/voices?languageCode=fil-PH&key=${gkey}`);
    const out = await r.json().catch(() => ({}));
    if (!r.ok) return json({ error: "google_error", detail: out }, 502);
    return json((out.voices ?? []).map((v: any) => ({ name: v.name, gender: v.ssmlGender })));
  }
  if (req.method !== "POST") return json({ error: "method" }, 405);

  const body = await req.json().catch(() => ({}));
  const text = String(body.text ?? "").trim();
  if (!text) return json({ error: "empty" }, 400);
  if (text.length > 400) return json({ error: "too_long" }, 413);
  let voice = String(body.voice ?? Deno.env.get("TTS_VOICE") ?? "").trim();
  if (voice && !/^fil-PH-[\w-]+$/i.test(voice)) voice = "";

  // Already made? Serve the stored copy.
  const path = (await sha256(`${voice}\n${text}`)) + ".mp3";
  const stored = await sb.storage.from("voice").download(path);
  if (!stored.error && stored.data) {
    return new Response(await stored.data.arrayBuffer(), {
      headers: { ...cors, "Content-Type": "application/octet-stream", "X-Voice-Cache": "hit" },
    });
  }

  // Otherwise make it with Google, store it, and send it.
  const synth = async (withName: boolean) =>
    await fetch(`https://texttospeech.googleapis.com/v1/text:synthesize?key=${gkey}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        input: { text },
        voice: withName && voice ? { languageCode: "fil-PH", name: voice } : { languageCode: "fil-PH" },
        audioConfig: { audioEncoding: "MP3", speakingRate: 0.95 },
      }),
    });
  let r = await synth(true);
  if (!r.ok && voice && r.status === 400) r = await synth(false); // unknown voice name: use the default Filipino voice
  const out = await r.json().catch(() => ({}));
  if (!r.ok || !out.audioContent) return json({ error: "google_error", status: r.status, detail: out?.error?.message ?? "" }, 502);

  const bytes = Uint8Array.from(atob(out.audioContent), (c) => c.charCodeAt(0));
  await sb.storage.from("voice").upload(path, bytes, { contentType: "audio/mpeg", upsert: true });
  return new Response(bytes, { headers: { ...cors, "Content-Type": "application/octet-stream", "X-Voice-Cache": "miss" } });
});
