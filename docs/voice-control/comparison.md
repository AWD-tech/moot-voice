# Voice control checks

The signed Mac host used the nine updated worker files. The earlier user edits in other files were excluded. An isolated copy passed 402 tests and all seven installer checks.

| Scenario | Result |
| --- | --- |
| Short pause before an app name | Simulated recognition kept the target open or asked for clarification. |
| Correction or unrelated reply | A single recognized app could complete the request. Expired, ambiguous or interrupted lookups did not issue the original foreground action. |
| Finger snaps | The active rule was retired. Historical snap phrases are rejected locally. Other sound and motion commands remain available. |
| Asking for available controls | A simulated window exposed numbered roles, common labels and states. A changed label invalidated the choice. The live foreground window during iPhone Mirroring had no verifiable targets. |
| Microphone | Mac Moot showed Listening after the update. Human speech accuracy and end-to-end comparison against other products remain unmeasured. |

The [observations](reports/observations.md) explain the feature choices. The interaction tests use fixtures unless marked live.
