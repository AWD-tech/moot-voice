# Credits

Moot is a macOS voice and desktop assistant by AWD and the Moot contributors. The icon and colors come from the earlier Moot project. The [MIT license](LICENSE) retains the original credits for Milind Soni, the OpenMausBot contributors, AWD and the Moot contributors. Skydive inspired the compact voice interface and on-screen guidance.

## Speech and vision

| Project | Contribution |
| --- | --- |
| [OpenAI Whisper](https://github.com/openai/whisper) | English speech recognition. The whisper.cpp project publishes [Tiny English Q5_1](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-tiny.en-q5_1.bin) for fast live previews and [Base English Q5_1](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-base.en-q5_1.bin) for final transcripts. |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) and [pywhispercpp](https://github.com/absadiki/pywhispercpp) | Local speech inference and Python bindings. |
| [Silero VAD](https://github.com/snakers4/silero-vad) and [Microsoft ONNX Runtime](https://github.com/microsoft/onnxruntime) | Moot runs the Silero ONNX model locally to distinguish speech from background noise. |
| [Apple](https://developer.apple.com/documentation/) | AppKit, AVFoundation, Accessibility, Quartz, Vision and macOS system speech. |
| [eSpeak NG](https://github.com/espeak-ng/espeak-ng) | Optional, separately installed open-source speech synthesis executable. |
| [Steelman Labs](https://github.com/Steelman-Labs/dexter) | Optional [Dexter-1-0.8B](https://huggingface.co/SteelmanLabs/Dexter-1-0.8B) visual desktop control, local server and MCP tools under [Apache 2.0](https://github.com/Steelman-Labs/dexter/blob/v0.1.2/LICENSE). Moot adds local launch settings, a checkpoint pin and a lower-memory loader for Apple silicon. |

## Optional Juno and Mira voices

[Voice by Underdog Woof](https://underdog.ai) · Copyright 2026 Conway

Juno and Mira use [Underdog Woof by LoyalAI](https://huggingface.co/LoyalAI/Underdog-Woof). The optional installer downloads the original runtime, weights, [license](https://huggingface.co/LoyalAI/Underdog-Woof/blob/main/LICENSE) and [notice](https://huggingface.co/LoyalAI/Underdog-Woof/blob/main/NOTICE) separately. The Underdog Non-Commercial License 1.0 governs those files and their audio. Commercial use requires a separate license. See the [installation notes](docs/optional.md) before enabling these voices.

Underdog credits [Kyutai’s Mimi](https://huggingface.co/kyutai/mimi) for the adapted audio decoder, [LibriTTS-R by Yuma Koizumi and colleagues](https://www.openslr.org/141/) and [Emilia-YODAS by the Amphion team](https://huggingface.co/datasets/amphion/Emilia-Dataset) for training data, each under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Tools and integrations

- [skills.sh](https://skills.sh/) and [Skillboy](https://vowful-lasso-j5p9.here.now/) provide public skill directories. Individual skill authors retain their own licenses.
- [PyObjC](https://github.com/ronaldoussoren/pyobjc) bridges Python and macOS. [NumPy](https://numpy.org/) processes audio.
- [HTTPX](https://www.python-httpx.org/) handles HTTP. The [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) connects the visual fallback.
- [Astral uv](https://github.com/astral-sh/uv) installs Python and resolves dependencies. [Hugging Face](https://huggingface.co/) hosts model downloads.
- Optional conversation integrations use OpenRouter through OpenCode credentials, OpenAI Codex, Google Antigravity or xAI Grok. Each service has its own terms and credentials.

Moot’s MIT license covers its own code. Third-party tools, models, voices and services retain their respective terms.

### Interface audio

Moot's synthesized button tap adapts three resonances from [Cuelume](https://cuelume.dev/), version 0.2.8. The [MIT notice](licenses/Cuelume.txt) is included. The microphone and stop cues are original local sounds.
