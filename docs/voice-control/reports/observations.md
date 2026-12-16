# Observed differences

- Confirmed in source. [Freefall](https://github.com/walidboulanouar/freefall/blob/49a36d7b450b8f146618f6f240d7ba27dfef876b/src/freefall/brain/loop.py) reobserves during model-driven tasks. [OpenSkydive](https://github.com/nafisfaysal/OpenSkydive/blob/3fdacc372ddf80f18f7cb0e863e9c843c08784a5/docs/GUIDE.md) offers a visual guide with a separate action review.
- Confirmed in source. [Altitude](https://github.com/carbongotfound/altitude/blob/2bc7d2fad6f7316f2bdc336d62c91a6e3daef21b/Sources/AltitudeCore/Input.swift#L46-L60) yields to manual activity. [LocalDive](https://github.com/EschatiaLabs/localdive/blob/8ae53bbf0b78b6c87e87aaf27d3001910a8b89dd/tests/session/test_duplex.py) tests interrupted speech, echo and corrections.
- Confirmed on Moot db60e20 using simulated input. With the numbers overlay active, 320 ms of silence after "Hide" could issue an app hide before "numbers" was available. The active application depended on focus at dispatch.
- Inferred. Explicit control discovery and delaying incomplete commands should reduce unnecessary restarts and misdirected actions.
- Unknown. Relative real-world accuracy on the same microphone, user, task and machine. No competitor was run for this comparison.
