# Hands-free control on Mac

## Spoken turns
- Wait through a short pause after an incomplete window command. Once speech ends, never turn a bare "hide" or "minimize" into a foreground action. Ask which app. Explicit "this window", typed commands and full targets keep their current meaning.
- A brief reply with an unambiguous installed app name can complete a missing app target. Keep only the pending verb in memory, expire it within 10 seconds, consume it once and clear on stop, microphone changes, unrelated turns or interruption. If safe completion cannot be established, require a full command. Never act on a partial transcript or treat a correction as consent.
- Route direct corrections like "Actually, open Notes" or "No, I meant minimize Chrome" through the same checks as the full request. Avoid changing quoted dictation, negatives, multi-step plans, confirmations, or questions. Recheck the named target from scratch.
- Exercise short pauses, delayed decoding, normal commands, cancelled reviews, echo or cue residue, unrelated speech and ambiguous names. Verify the request and dispatch paths with an isolated driver.

## Finding visible controls
- Support natural questions about available buttons. Use the current focused window, not a cached list or provider guess. Show current control numbers and speak short labels when safe. Never press on discovery. Reject a stale number and offer fresh options, without replaying the click.
- Stop on human input or a changed target. Never infer success from an input event. Do not send screen data to providers.
