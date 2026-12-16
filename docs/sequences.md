# Voice sequences

A sequence is a set of two to eight linked actions. You can speak your own steps or use one of 13,138 numbered combinations. Say “Find sequences for Preview” to hear two matches, or “What does sequence 19 do?” to preview a shortcut.

| Say | What happens |
| --- | --- |
| “Can you minimize the open ChatGPT app?” | Moot locates the named app directly. It checks that the window is minimized. |
| “Bring it back” | Restores the same window, even if a different app now has focus. |
| “Run sequence 3” | Switches to ChatGPT, minimizes its window and restores it after approval. |
| “Run sequence 19” | Does the same thing in Preview. Start with a document open. |
| “Switch to Preview then zoom in” | Uses Preview’s Zoom In menu item. |
| “Switch to Safari then find” | Opens Find in the current Safari window if the command is available. |
| “Switch to Calendar then menu week view” | Changes the calendar view where supported. |

When Moot reads the steps, listen for the right apps and actions. Say **Confirm** after it finishes, or **Cancel**. A review expires after 45 seconds. **Stop** interrupts the remaining steps. Completed actions stay in effect. To interrupt a spoken reply, say **Stop**. Wait for **Listening** before giving a replacement request.

The catalog covers 25 apps. Each number stands for a distinct combination of actions and targets. Many numbers reuse an action with different apps. The tests simulate macOS controls and compare the resulting action lists. Every number is also checked through the spoken-number parser. Actual results depend on your microphone, language, permissions, installed apps and available controls.

## Search offline

From the repository, run the following commands to generate an HTML guide and CSV file. They use no network connection.

```sh
python3 scripts/export_sequences.py
open .build/Moot-sequences.html
```

## Limits

- Use an app with an open window. Open and switch commands may launch installed apps.
- Menu matching requires a unique enabled English label. Moot checks the expected effect, such as a new focused window or a changed zoom value. It skips a menu command if it cannot identify a way to verify it. Track changes and date navigation currently stop here.
- Copy replaces the clipboard. Hide affects all windows in the app. Minimizing affects one window. Full-screen windows can refuse minimize.
- If the target changes, the user takes over or a step cannot be verified, Moot stops. Check the current step before retrying. Earlier changes remain in effect.
- For typing, Moot checks the field, selection and original value, inserts once and reads the resulting value. Password fields and controls without readable selections are unsupported.
- The catalog is tested with simulated windows. A verified interface change only establishes the observed effect. A clipboard revision, for example, cannot prove the clipboard has the intended text.
