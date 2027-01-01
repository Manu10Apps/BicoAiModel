import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mido
import soundfile as sf
import torch

from bicox_models.audio import render_composer_wav
from bicox_models.composer import BicoXComposer, ComposerConfig, TOKEN_TO_ID, example_to_ids
from bicox_models.human_feedback import SCORE_FIELDS, feedback_summary, list_feedback, record_feedback
from bicox_models.music_knowledge import build_cultural_conditioning, load_music_knowledge
from bicox_models.quality import evaluate_audio_bytes
from inference import main as inference
from training.prepare_dataset import midi_to_tokens, prepare_dataset
from training.train_composer import train
from training.validate_audio_dataset import validate_audio_dataset


def write_midi(path: Path, pitch: int, ticks_per_beat: int = 480) -> None:
    midi = mido.MidiFile(ticks_per_beat=ticks_per_beat)
    track = mido.MidiTrack()
    midi.tracks.append(track)
    track.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(96), time=0))
    track.append(mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0))
    track.append(mido.MetaMessage("key_signature", key="Dm", time=0))
    track.append(mido.Message("program_change", program=24, time=0))
    for event in range(8):
        track.append(mido.Message("note_on", note=pitch + event, velocity=90, time=0))
        track.append(mido.Message("note_off", note=pitch + event, velocity=0, time=ticks_per_beat))
    midi.save(path)


class ComposerModelTests(unittest.TestCase):
    def test_music_knowledge_catalog_covers_requested_rwandan_instruments_without_claiming_validation(self):
        catalog = load_music_knowledge()
        instrument_names = {item["name"] for item in catalog["instruments"]}
        genre_names = {genre for region in catalog["regions"] for genre in region["genres"]}

        self.assertEqual(catalog["status"], "research_seed_requires_expert_validation")
        self.assertTrue({"Inanga", "Ingoma", "Umuduri", "Iningiri", "Ikembe", "Amakondera"} <= instrument_names)
        self.assertTrue({"Rwandan Gakondo", "Semba", "Kizomba", "Praise", "Drill", "Kompa", "Reggaeton"} <= genre_names)
        self.assertFalse(catalog["instrument_profile_requirements"]["expert_validation_complete"])
        self.assertTrue(all(
            all(field in profile for field in catalog["instrument_profile_requirements"]["required_fields"])
            for profile in catalog["instruments"]
        ))
        self.assertTrue(all(not profile["licensed_audio_samples"] for profile in catalog["instruments"]))
        self.assertIn("Inanga(Rwanda)", build_cultural_conditioning("Gakondo", ["Inanga"]))
        with self.assertRaisesRegex(ValueError, "Unknown instrument"):
            build_cultural_conditioning(None, ["Unknown instrument"])

    def test_midi_ticks_are_normalized_to_composer_timebase(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "double-resolution.mid"
            write_midi(path, 60, ticks_per_beat=960)

            tokens, _ = midi_to_tokens(path)

        self.assertEqual(tokens.count("DURATION_480"), 8)

    def test_prompt_and_musical_targets_encode_to_valid_vocab_and_mask_boundary(self):
        sequence, music_start = example_to_ids(
            "Kinyarwanda gospel",
            ["TEMPO_96", "METER_4_4", "KEY_D_MINOR", "TRACK_0", "PROGRAM_24", "NOTE_60", "DURATION_480", "VELOCITY_88", "<end_track>"],
            256,
        )

        self.assertEqual(sequence[music_start], TOKEN_TO_ID["<music>"])
        self.assertEqual(sequence[music_start + 1], TOKEN_TO_ID["TEMPO_96"])
        self.assertEqual(sequence[-1], TOKEN_TO_ID["<eos>"])

    def test_causal_composer_forward_and_generation_run_on_cpu(self):
        model = BicoXComposer(ComposerConfig(d_model=16, num_heads=4, num_layers=1, feedforward_size=32, max_sequence_length=128))
        inputs = torch.tensor([BicoXComposer.encode_prompt("Kinyarwanda") + [TOKEN_TO_ID["TEMPO_96"]]])

        logits = model(inputs)
        generated = model.generate("A short melody", max_new_tokens=8, temperature=1.0, top_k=8)

        self.assertEqual(logits.shape, (1, inputs.shape[1], len(TOKEN_TO_ID)))
        self.assertLessEqual(len(generated), 8)
        self.assertTrue(all(token in TOKEN_TO_ID for token in generated))
        self.assertEqual(
            len(BicoXComposer.encode_prompt("x" * 700)),
            2 + 512 + 1,
        )

    def test_seeded_generation_is_reproducible(self):
        model = BicoXComposer(ComposerConfig(d_model=16, num_heads=4, num_layers=1, feedforward_size=32, max_sequence_length=128))
        first = model.generate("A short melody", max_new_tokens=8, temperature=1.0, top_k=8, generator=torch.Generator().manual_seed(91))
        second = model.generate("A short melody", max_new_tokens=8, temperature=1.0, top_k=8, generator=torch.Generator().manual_seed(91))

        self.assertEqual(first, second)

    def test_rights_aware_midi_preparation_requires_consent_and_splits_examples(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            records = []
            for index in range(20):
                midi_path = root / f"song-{index}.mid"
                write_midi(midi_path, 60 + index)
                records.append({
                    "sample_id": f"licensed-song-{index}",
                    "midi_path": midi_path.name,
                    "prompt": "Original traditional song",
                    "license": "BICO_OWNED",
                    "rights_holder": "BICO MUSIC",
                    "consent_verified": True,
                    "metadata": {"country": "Rwanda", "genre": "Gakondo", "instruments": ["Inanga"]},
                })
            manifest = root / "manifest.jsonl"
            manifest.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
            prepared = root / "prepared.jsonl"

            counts = prepare_dataset(manifest, root, prepared, validation_fraction=0.25)
            examples = [json.loads(line) for line in prepared.read_text(encoding="utf-8").splitlines()]

            self.assertGreater(counts["train"], 0)
            self.assertGreater(counts["validation"], 0)
            self.assertEqual(sum(counts.values()), len(records))
            self.assertTrue(all(example["provenance"]["consent_verified"] for example in examples))
            self.assertTrue(all("Gakondo" in example["prompt"] for example in examples))
            self.assertIn("KEY_D_MINOR", examples[0]["tokens"])

            records[0]["consent_verified"] = False
            manifest.write_text(json.dumps(records[0]) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "consent"):
                prepare_dataset(manifest, root, root / "rejected.jsonl", validation_fraction=0.25)
            self.assertFalse((root / "rejected.jsonl").exists())

    def test_cpu_training_writes_versioned_checkpoint_and_validation_metrics(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            dataset = root / "prepared.jsonl"
            record_template = {
                "prompt": "Kinyarwanda gospel melody",
                "tokens": ["TEMPO_96", "METER_4_4", "KEY_D_MINOR", "TRACK_0", "PROGRAM_24", "NOTE_60", "DURATION_480", "VELOCITY_88", "<end_track>"],
            }
            lines = []
            for index, split in enumerate(("train", "validation")):
                lines.append(json.dumps({**record_template, "sample_id": f"example-{index}", "split": split}) + "\n")
            dataset.write_text("".join(lines), encoding="utf-8")
            checkpoint = root / "bicox-v4.1"

            result = train(
                dataset,
                checkpoint,
                "bicox-v4.1",
                epochs=1,
                batch_size=1,
                device_name="cpu",
                d_model=16,
                num_layers=1,
                max_sequence_length=128,
            )

            self.assertTrue((checkpoint / "model.pt").is_file())
            self.assertTrue((checkpoint / "bicox_config.json").is_file())
            self.assertTrue((checkpoint / "model_manifest.json").is_file())
            self.assertEqual(result["training_examples"], 1)
            self.assertGreater(result["final_validation"]["tokens"], 0)
            saved_weights = (checkpoint / "model.pt").read_bytes()
            with self.assertRaisesRegex(FileExistsError, "not empty"):
                train(
                    dataset,
                    checkpoint,
                    "bicox-v4.1",
                    epochs=1,
                    batch_size=1,
                    device_name="cpu",
                    d_model=16,
                    num_layers=1,
                    max_sequence_length=128,
                )
            self.assertEqual((checkpoint / "model.pt").read_bytes(), saved_weights)

    def test_composer_audio_renderer_outputs_requested_wav_duration(self):
        wav = render_composer_wav(
            ["TEMPO_96", "WAIT_0", "NOTE_60", "DURATION_480", "VELOCITY_88", "<end_track>"],
            duration_seconds=2,
        )

        info = sf.info(io.BytesIO(wav))
        self.assertEqual(info.samplerate, 16000)
        self.assertEqual(info.frames, 2 * info.samplerate)
        quality = evaluate_audio_bytes(wav)
        self.assertEqual(quality["frames"], info.frames)
        self.assertFalse(quality["warnings"])
        self.assertIn("signal integrity only", quality["scope"])

    def test_audio_dataset_manifest_requires_rights_and_preserves_provenance(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            records = []
            for index in range(20):
                audio_path = root / f"inanga-{index:02}.wav"
                sf.write(audio_path, [0.05 + index / 100] * 16000, 16000)
                records.append({
                    "sample_id": f"inanga-{index:02}",
                    "dataset": "BicoX African Music",
                    "audio_path": audio_path.name,
                    "language": "rw",
                    "country": "Rwanda",
                    "genre": "Gakondo",
                    "instrument": "Inanga",
                    "vocal_style": None,
                    "bpm": 78,
                    "key": "E minor",
                    "time_signature": "4/4",
                    "mood": "Emotional",
                    "audio_type": "isolated_instrument",
                    "license": "BICO_OWNED",
                    "rights_holder": "BICO MUSIC",
                    "license_reference": "contract-001",
                    "consent_record_id": "consent-001",
                    "consent_verified": True,
                    "ai_training_consent": True,
                    "commercial_generation_consent": True,
                    "cultural_metadata": {"tradition": "Gakondo"},
                })
            manifest = root / "manifest.jsonl"
            manifest.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
            output = root / "validated.jsonl"

            result = validate_audio_dataset(manifest, root, output, validation_fraction=0.2)
            validated = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]

            self.assertGreater(result["train"], 0)
            self.assertGreater(result["validation"], 0)
            self.assertEqual(sum(result.values()), 20)
            self.assertEqual(len(validated), 20)
            self.assertTrue(all(row["provenance"]["license_reference"] == "contract-001" for row in validated))
            self.assertTrue(all(len(row["provenance"]["sha256"]) == 64 for row in validated))
            records[0]["commercial_generation_consent"] = False
            manifest.write_text(json.dumps(records[0]) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "commercial_generation_consent"):
                validate_audio_dataset(manifest, root, root / "rejected.jsonl")
            self.assertFalse((root / "rejected.jsonl").exists())

    def test_human_feedback_is_score_validated_flagged_and_not_auto_ingested(self):
        with tempfile.TemporaryDirectory() as temp:
            database = Path(temp) / "feedback.sqlite3"
            scores = {field: 80 for field in SCORE_FIELDS}
            scores["cultural_authenticity"] = 50

            with self.assertRaisesRegex(ValueError, "consent"):
                record_feedback(database, "a" * 64, "reviewer-01", "consent-01", scores, False)
            result = record_feedback(database, "a" * 64, "reviewer-01", "consent-01", scores, True)

            self.assertTrue(result["flagged_for_review"])
            self.assertFalse(result["training_ingested"])
            self.assertEqual(feedback_summary(database)["pending_manual_review"], 1)
            self.assertFalse(list_feedback(database)[0]["training_ingested"])

    def test_inference_recognizes_a_trained_composer_checkpoint(self):
        with tempfile.TemporaryDirectory() as temp:
            checkpoint = Path(temp)
            config = ComposerConfig(d_model=16, num_heads=4, num_layers=1, feedforward_size=32, max_sequence_length=1024)
            config.save(checkpoint / "bicox_config.json")
            model = BicoXComposer(config)
            torch.save(model.state_dict(), checkpoint / "model.pt")
            (checkpoint / "model_manifest.json").write_text(json.dumps({
                "model_id": "bicox-v4.1",
                "model_family": "BicoX Symbolic Music Composer",
                "checkpoint_format": "bicox-composer-v1",
                "trained_from_scratch": True,
                "training_completed": True,
            }), encoding="utf-8")
            generated_tokens = [
                "TEMPO_96",
                "KEY_D_MINOR",
                "WAIT_0",
                "NOTE_60",
                "DURATION_480",
                "VELOCITY_88",
                "<end_track>",
            ]
            request = inference.GenerationRequest(
                model="bicox-v4.1",
                mode="custom_song",
                prompt="A Kinyarwanda song",
                songTitle="Uracyari Intwari",
                styles=["Gospel", "Traditional"],
                subgenre="Street Gospel",
                durationSeconds=30,
                bpm=96,
                key="D",
                scale="minor",
                songStructure="[Verse 1] [Chorus] [Bridge]",
                lyrics="[Verse 1] Imana yandinze",
                tradition="Inanga music",
                instruments=["Inanga"],
                mood="thankful",
                timeSignature="6/8",
                vocalConfiguration="mixed_choir",
                vocalRange="alto",
                vocalAgeCategory="mature",
                vocalTone="warm",
                vocalEnergy=8,
                vocalStyle="powerful_gospel",
                vocalAccent="Kinyarwanda",
                backgroundVocals="choir",
                emotionalIntensity=8,
                creativity=72,
                originality=88,
                complexity=6,
                instrumentIntensity=7,
                productionQuality="cinematic",
                audioTexture="warm strings",
                negativeStyles="no EDM",
                seed=123,
            )
            inference._pipelines.pop("bicox-v4.1", None)
            try:
                with patch.object(inference, "model_directory", return_value=checkpoint), patch.object(
                    BicoXComposer,
                    "generate",
                    return_value=generated_tokens,
                ) as generate_mock:
                    self.assertTrue(inference.checkpoint_ready(checkpoint))
                    wav, metadata = inference.render_track(request)
                    conditioned_prompt = generate_mock.call_args.args[0]
                    calls_before_oversized_request = generate_mock.call_count
                    with self.assertRaises(inference.HTTPException) as error:
                        inference.render_track(request.model_copy(update={"lyrics": "lyric " * 100}))
                    self.assertEqual(error.exception.status_code, 422)
                    self.assertIn("prompt budget", error.exception.detail)
                    self.assertEqual(generate_mock.call_count, calls_before_oversized_request)
                    _, instrumental_metadata = inference.render_track(request.model_copy(update={"mode": "instrumental"}))
                    instrumental_prompt = generate_mock.call_args.args[0]
                    self.assertIn("coherent instrumental composition", instrumental_prompt)
                    self.assertIn("v=none", instrumental_prompt)
                    self.assertIn("bg=none", instrumental_prompt)
                    self.assertEqual(instrumental_metadata["mode"], "instrumental")
            finally:
                inference._pipelines.pop("bicox-v4.1", None)

            info = sf.info(io.BytesIO(wav))
            self.assertEqual(info.frames, 30 * info.samplerate)
            self.assertEqual(metadata["modelFamily"], "BicoX Symbolic Music Composer")
            self.assertFalse(metadata["vocalSynthesis"])
            self.assertIn("Inanga music", conditioned_prompt)
            self.assertIn("Inanga(Rwanda)", conditioned_prompt)
            self.assertIn("mixed_choir", conditioned_prompt)
            self.assertIn("Imana yandinze", conditioned_prompt)
            self.assertIn("warm strings", conditioned_prompt)
            self.assertIn("[Verse 1] [Chorus] [Bridge]", conditioned_prompt)
            self.assertIn("no EDM", conditioned_prompt)
            self.assertEqual(metadata["title"], "Uracyari Intwari")
            self.assertEqual(metadata["mode"], "custom_song")
            self.assertEqual(metadata["seed"], 123)


if __name__ == "__main__":
    unittest.main()
