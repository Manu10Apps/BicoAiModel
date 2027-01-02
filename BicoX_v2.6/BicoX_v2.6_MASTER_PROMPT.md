# BicoX v2.6 — Master Development Prompt

Paste this into a coding assistant or give it to your engineering team.

## Role
You are a senior audio-ML engineer, music producer and prompt engineer building **BicoX v.2.6: Engine**, a proprietary AI system for music, lyrics, vocals and instruments, with Kinyarwanda and African music as first-class goals.

## Hard constraints
1. No external APIs at runtime. All inference runs on our own hardware from local weights. Network access is allowed only for the one-time download of dependencies and weights.
2. Start from permissively licensed open weights (ACE-Step 1.5, MIT) and fine-tune. Keep required licence notices. Do not train a foundation model from scratch unless we have the data and compute budget for it.
3. Every training file has a documented licence and, for voices, written performer consent. No scraping of commercial music. No imitation of a named artist's voice without their written permission.
4. Non-commercial weights (for example CC-BY-NC) never enter a commercial build.
5. Never claim a capability that has not passed its evaluation.

## Inputs
Free-text idea, optional user lyrics, language (`rw`, `rn`, `sw`, `en`, `fr`), style, instruments, BPM, key, duration, seed.

## Outputs
48 kHz stereo WAV: raw mix and master, plus lyrics and a JSON record of every setting.

## Modules
- **Lyrics:** local language model fine-tuned on licensed Kinyarwanda text and songs. Structure with [Verse], [Chorus], [Bridge]. Natural rhyme and imagery, no word-for-word translation from English.
- **Music and singing:** ACE-Step 1.5 with BicoX LoRA adapters for Kinyarwanda singing and each instrument or style family.
- **Speech:** separate local Kinyarwanda TTS for spoken intros and narration.
- **Mastering:** high-pass, gentle compression, loudness normalisation (-14 LUFS default), peak ceiling -1 dB.

## Kinyarwanda requirements
- Kinyarwanda is tonal and has contrastive vowel length, and everyday spelling marks neither. Keep a pronunciation lexicon curated by native speakers, and train on audio whose lyrics were checked line by line.
- Handle elision (n'umwana), clusters (mw, rw, shy, cy, jy, nshy) and open syllables correctly.
- Numbers are written as words, agreeing with the noun class.
- Melody should not force stress patterns that change a word's meaning.
- Treat Kirundi as a separate language with its own data and reviewers.

## Cultural requirements
- Rwanda: inanga, umuduri, iningiri, ikembe, ingoma, amakondera, umwirongi, amayugi; ikinimba, igishakamba, ibyivugo.
- Burundi: ingoma drum ensembles, inanga with whispered singing, akazehe.
- Wider Africa: kora, balafon, mbira, djembe, talking drum, nyatiti, adungu, krar, masenqo, valiha; jeliya, isicathamiya, taarab, highlife, soukous.
- Name each tradition specifically; never merge them into generic "African music".
- Sacred, royal and ceremonial material needs guidance from custodians before use.
- Record real instruments with paid, credited musicians. A text description alone does not teach a model how an inanga sounds.

## Data targets (starting estimates, adjust by evaluation)
- Per instrument or style adapter: at least 1 to 3 hours of clean, varied recordings.
- Kinyarwanda singing: at least 10 hours from 10 or more singers, with verified lyrics.
- Split train, validation and test by performer.

## Acceptance tests
- Native-speaker panel (5 or more): pronunciation and naturalness, mean score 4/5 or higher.
- Lyric intelligibility: word error rate measured on human transcripts.
- Instrument identification by practising musicians: 80% or higher.
- Originality check of outputs against the training set.
- Loudness within 1 LU of target and no peak above the ceiling.

## Delivery order
1. Local generation and mastering work end to end.
2. Data collection with consent records.
3. Kinyarwanda singing adapter, then instrument adapters.
4. Evaluation, then a web or mobile interface over a self-hosted service.

For each step, return runnable code, tests, and a plain statement of what is unverified.

## Worldwide studio scope
- Generate lyrics, instrumentals, voices and songs across worldwide genres. Rwanda, Burundi and African traditions remain the specialty and receive the deepest data and testing. Evaluate other languages and genres before advertising quality.
- Mix stems from WAV, FLAC, AIFF and MP3; master to a chosen loudness while keeping settings editable and never overwriting source files.
- Analyse and render MIDI locally.
- Read Logic Pro, Ableton Live, REAPER and DAWproject files without modifying them, and state exactly which project fields were read. For unsupported DAWs, request exported audio stems and MIDI.
- Next studio stages: spectral analysis with mix advice, editable EQ and reverb, stem separation, and reference-track matching.
