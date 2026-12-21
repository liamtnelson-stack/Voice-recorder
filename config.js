// Shared family store (Supabase). Leave blank to record on one phone only.
// Fill in from Supabase → Project Settings → API after running supabase/setup.sql:
//   url: the Project URL (https://xxxx.supabase.co)
//   key: the "publishable" (or "anon public") key
// Both are safe to publish: row security only lets family members who joined with the family code read or write.
window.SA_CONFIG = {
  url: 'https://ytbsikizorpwcrmnagmd.supabase.co',
  key: 'sb_publishable_CI04sGEPBXtOl6vQbAtrLQ_1pLAWJFv',
  // Turn on once his model is trained and the 'transcribe' function is deployed.
  speak: false,
  // Natural Filipino voice for the Speak tab: turn on once the 'tts' function is deployed.
  tts: true,
  voice: 'fil-PH-Wavenet-D'   // a Google voice name such as 'fil-PH-Wavenet-A'; blank = Google's default Filipino voice
};
