# BicoX v.2.6: Engine

## Setup (internet needed once)
Needs Python 3.11 or 3.12; an NVIDIA GPU is recommended.

    git clone https://github.com/ACE-Step/ACE-Step-1.5.git
    cd ACE-Step-1.5
    # install as its README describes, then run its Gradio app once to download the weights
    pip install -r /path/to/BicoX_v2.6/requirements.txt   # into the same environment

## Make a song (offline)
From the BicoX_v2.6 folder:

    python -m bicox.cli "warm song about home" --acestep-root /path/to/ACE-Step-1.5 \
      --style ikinimba --instruments inanga ingoma --lyrics-file my_song.txt

Generation writes two 48 kHz stereo 24-bit WAV files: `_raw.wav` and `_master.wav`, plus a JSON setting record beside the master.

## Browser interface
From the project folder:

    python -m bicox.web --host 127.0.0.1 --port 7860 --acestep-root /path/to/ACE-Step-1.5 \
      --worker-python /path/to/ACE-Step-1.5/.venv/Scripts/python.exe --device cpu

Open `http://127.0.0.1:7860`. Generation requires a local ACE-Step installation and downloaded weights.
The browser server delegates inference to the ACE-Step environment; keep it separate from the UI's Python environment when they differ.
Generation runs as a background job and the page polls its status, so slow CPU inference does not hold a single browser request open.
CPU generation defaults to a 5-second preview because longer renders can take hours; change the duration explicitly when desired. It uses a one-hour timeout by default; set `ACESTEP_GENERATION_TIMEOUT` to override it. The interface displays elapsed time and prevents overlapping generation jobs.

## Teach it Kinyarwanda and Rwandan instruments
1. Record with consenting performers; add the sidecar files described in `bicox/data.py`.
2. `python -m bicox.data raw_recordings dataset`
3. Train a LoRA on `dataset/train` in ACE-Step's LoRA Training tab. Dataset preparation uses performer-separated `train`, `val`, and `test` folders.
4. Generate with `--lora /path/to/adapter`.

## Worldwide music
Put any genre in the idea text and set `--language` to a language code (for example `es`, `hi`,
`ja`, `rw`). The browser language field also accepts free text. The base model is intended for
worldwide styles; quality varies by language and genre and must be evaluated before it is advertised.
Rwanda, Burundi and wider African traditions remain BicoX's specialty and need their own consented
recordings, adapters and evaluation.

## Studio tools
    python -m bicox.studio mix stems_folder song.wav
    python -m bicox.studio mix stems_folder song.wav --settings mix.json --lufs -14
    python -m bicox.studio master input.mp3 mastered.wav
    python -m bicox.studio midi song.mid
    python -m bicox.studio render song.mid soundfont.sf2 song.wav   # needs FluidSynth installed
    python -m bicox.studio project MySong.logicx

Mix/master accepts WAV, FLAC, AIFF and MP3 input when the local libsndfile build can decode it.
Outputs are 48 kHz stereo 24-bit WAV; source audio and project files are never modified.
Mix settings are a JSON object keyed by stem filename, for example:

    {"lead.wav": {"gain_db": -1.5, "pan": -0.2}}

MIDI can be analysed without a SoundFont. MIDI rendering requires a local FluidSynth executable
and a SoundFont file; rendered MIDI is audio and can then be mixed or mastered.

| Project | What is read |
|---|---|
| Logic Pro `.logicx` | project metadata and referenced audio filenames |
| Ableton `.als` | tempo and track names/types |
| REAPER `.rpp` | tempo and track names |
| `.dawproject` | tempo and track names |
| FL Studio, Pro Tools, others | not read: export WAV stems and MIDI |

Project reading is metadata-only; plugin chains, automation and arrangement are not analysed.
Mixing applies role-based levels and high-pass filtering using filename hints, then masters the sum;
review the result by ear. Spectral analysis, EQ/reverb controls, stem separation and reference-match
analysis are future work, not current capabilities.

## Status
- Tested: text handling, caption building, mastering, dataset checks and studio metadata/audio flows.
- Not yet verified end to end: ACE-Step generation, LoRA loading, lyrics model and speech.
- ACE-Step's installed `VALID_LANGUAGES` has 50 codes, but neither `rw` nor `rn`; BicoX passes both
  to the model as `unknown`. Kinyarwanda and Kirundi pronunciation and singing remain unverified
  until separately consented adapters are trained and evaluated.
- `facebook/mms-tts-kin` is non-commercial. For a product, train your own voice or check Digital Umuganda's
  CC-BY-SA model (a different format, not wired in here).
- ACE-Step is MIT licensed: keep its licence notice.
