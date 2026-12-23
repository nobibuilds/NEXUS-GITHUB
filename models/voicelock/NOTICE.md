# NEXUS Voice Lock — model files

| File | What it is | Source | Licence |
|---|---|---|---|
| `wespeaker_en_voxceleb_resnet34_LM.onnx` | Speaker-embedding network (ResNet34, large-margin fine-tuned), 256-dim voiceprints, 16 kHz | WeSpeaker project, trained on VoxCeleb; ONNX export from the sherpa-onnx `speaker-recongition-models` release | WeSpeaker pretrained models: CC BY 4.0 (VoxCeleb data CC BY 4.0); sherpa-onnx export tooling Apache-2.0 |
| `cohort_wespeaker_resnet34_LM.npy` | 578 voiceprints (numbers, not audio) of 200 LibriSpeech speakers, used to calibrate thresholds against impostors | Computed by NEXUS from LibriSpeech `train-clean-100` | LibriSpeech: CC BY 4.0 |

SHA-256 of the model: `ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b`
(checked by `python -m core.voicelock.models --verify`; a missing model is
downloaded from
`https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx`
and refused if the hash differs).

Attribution: H. Wang et al., "WeSpeaker: A Research and Production oriented
Speaker Embedding Learning Toolkit", ICASSP 2023. A. Nagrani, J. S. Chung,
A. Zisserman, "VoxCeleb". V. Panayotov et al., "LibriSpeech".

Your own voice profile is never stored here: it is created on your PC in
`config/voicelock/`, encrypted for your Windows account, and is excluded from
git and from every NEXUS ZIP.
