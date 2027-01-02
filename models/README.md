# Local BicoX checkpoints

Keep proprietary model weights out of source control. Mount or copy each approved, BICO MUSIC-owned checkpoint into its own directory:

```text
models/
  bicox-v2.6/
  bicox-v4.0/
  bicox-v4.1/
```

Each BicoX model-version directory accepts only a native BicoX checkpoint with `bicox_config.json`, `model.pt`, and `model_manifest.json`, produced by the training pipeline in `training/`. The manifest's version must match the selected model slot. Arbitrary third-party pretrained weights are deliberately not accepted under BicoX version names. Research models and their weights must be evaluated, licensed, and integrated separately with clear attribution and lineage; they must never be presented as BICO MUSIC-trained weights.

The current native symbolic composer generates note/drum events and uses a basic local renderer; it does not synthesize voices or professional instrument audio.

An existing checkpoint with a different architecture needs a dedicated adapter; do not relabel an incompatible checkpoint as a working model. Keep the corresponding model card, training/evaluation records, dataset provenance, license, and version metadata alongside the privately stored release. The repository currently contains no trained weights.
