# Optional voices and visual control

Run these commands in the repository after `bash setup.sh`. You can use the system voice, local screen descriptions, drawing and direct desktop controls without either model below.

## eSpeak NG

Install [eSpeak NG](https://github.com/espeak-ng/espeak-ng) with `brew install espeak-ng`. Select **eSpeak NG** in Moot’s voice menu. Select **System** to return to macOS speech or **Off** for text only.

## Juno and Mira

[Voice by Underdog Woof](https://underdog.ai)

Read the [Underdog Non-Commercial License 1.0](https://huggingface.co/LoyalAI/Underdog-Woof/blob/main/LICENSE) and [notice](https://huggingface.co/LoyalAI/Underdog-Woof/blob/main/NOTICE). Commercial use requires separate permission. Credit Underdog Woof when sharing output. Do not train speech or audio models on the voices or their output.

If you accept the license, run the following command.

```sh
bash scripts/woof.sh --accept-woof-license
```

The installer verifies each download against its SHA-256 digest and installs the runtime and shared weights under `~/Library/Application Support/MootVoice/woof`. Reopen Moot and select **Juno** or **Mira**. Moot can also use an existing compatible `~/.local/bin/woof-tts` command. To disable the downloaded voices, select **System**, quit Moot and move the `woof` folder out of the runtime directory.

## Dexter-1

[Steelman Labs Dexter-1](https://huggingface.co/SteelmanLabs/Dexter-1-0.8B) supplies a visual fallback when direct control and text matching cannot find a requested target. It processes screen images and can move the pointer. Close sensitive windows first. Check the target before confirming an action. Use **Stop** to cancel.

```sh
bash scripts/dexter.sh
```

Allow several gigabytes for the checkpoint and its dependencies. The script downloads and verifies the [v0.1.2 source](https://github.com/Steelman-Labs/dexter/tree/v0.1.2), retains its Apache license, builds isolated client and server environments with uv and downloads a pinned checkpoint. It adjusts the installed MLX loader to convert individual tensors on CPU and pins model lookup to the downloaded revision.

Moot calls `~/Library/Application Support/MootVoice/control-mcp`. The launcher uses the local Dexter protocol endpoint on loopback. It can reuse an existing compatible local server. Only use this feature on a trusted machine. The first request can take a minute while the model loads. The script leaves existing Dexter settings alone and refuses to overwrite an existing launcher. To disable this installation, quit Moot and move its `control-mcp` launcher and `dexter` folder out of the runtime directory. The shared Hugging Face model cache remains available to other applications.

See [credits](../CREDITS.md) for upstream projects and terms.
