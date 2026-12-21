// Supabase Edge Function: transcribe
// The app sends a short WAV recording; this checks the caller is in the family group,
// forwards the audio to his private speech model, and returns the text.
//
// Secrets to set (Supabase → Edge Functions → Secrets):
//   ASR_URL    the model's endpoint URL (e.g. a Hugging Face Inference Endpoint)
//   ASR_TOKEN  the token that endpoint requires (kept here, never in the app)

import { createClient } from "npm:@supabase/supabase-js@2";

const cors = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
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

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: cors });
  if (req.method !== "POST") return json({ error: "POST a WAV file" }, 405);

  // Only family members may use the model.
  const sb = createClient(Deno.env.get("SUPABASE_URL")!, publishableKey(), {
    global: { headers: { Authorization: req.headers.get("Authorization") ?? "" } },
  });
  const { data: member, error: memberErr } = await sb.rpc("is_member");
  if (memberErr || member !== true) return json({ error: "not_member" }, 403);

  const audio = await req.arrayBuffer();
  if (audio.byteLength < 1000) return json({ error: "empty" }, 400);
  if (audio.byteLength > 1_500_000) return json({ error: "too_long" }, 413); // ~45 s of 16 kHz WAV

  const url = Deno.env.get("ASR_URL");
  if (!url) return json({ error: "not_configured" }, 503);

  let r: Response;
  try {
    r = await fetch(url, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${Deno.env.get("ASR_TOKEN") ?? ""}`,
        "Content-Type": "audio/wav",
        Accept: "application/json",
      },
      body: audio,
    });
  } catch (e) {
    return json({ error: "model_unreachable", detail: String(e).slice(0, 200) }, 502);
  }
  // A scaled-to-zero endpoint answers 503 while it wakes up.
  if (r.status === 503) return json({ error: "warming_up" }, 503);
  if (!r.ok) return json({ error: "model_error", status: r.status, detail: (await r.text()).slice(0, 300) }, 502);

  const out = await r.json().catch(() => ({}));
  const text = (Array.isArray(out) ? out[0]?.text : out?.text) ?? "";
  return json({ text: String(text).trim() });
});
