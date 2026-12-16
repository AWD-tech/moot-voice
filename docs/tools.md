# Voice tools

Moot handles the following examples locally. Say “List tools” to hear available names.

| Say | Result |
| --- | --- |
| “What is 18 times 7?” | 126 |
| “Convert five miles to kilometres” | About 8.05 kilometres |
| “What time is it in Tokyo?” | Current local time in Tokyo |
| “Save a draft saying Call Alex” | Review the text, then say “Confirm” or “Cancel”. |

Every confirmed draft creates a new text file in `~/Moot Drafts`. Moot never overwrites an existing draft. The calculator supports addition, subtraction, multiplication and division. The converter handles common units of length, weight, temperature, volume and time. The clock recognizes a limited set of English city names.

## Connect a local MCP tool

Moot can call an installed Model Context Protocol server over standard input and output. Each spoken name maps to one specific tool. A server runs with your account’s permissions and can perform other actions, including network requests. Only configure software you trust. Keep credentials out of the configuration, process arguments and spoken commands.

Create `~/Library/Application Support/MootVoice/tools.json` as your own regular file. Keep it private with mode `600`. The example below assumes you have already installed a trusted word counter. Replace both paths and the MCP tool name with those for your server.

```json
{
  "count words": {
    "command": "/absolute/path/to/python",
    "args": ["-I", "/absolute/path/to/server.py"],
    "tool": "count_words",
    "input": "text",
    "result": "number"
  }
}
```

Say “Use tool count words with six tall green trees.” Review the name and input. Say “Confirm” to run it once or “Cancel” to discard it.

- Use a lowercase spoken name, such as `count words`. The executable must use an absolute path. Process arguments are fixed by the configuration.
- Set `input` to the tool’s one text parameter. The words after “with” become that parameter only. For a tool without arguments, omit `input` and say “Use tool” followed by the name.
- Moot reports when a tool returns or fails. A response cannot independently verify an external change. Set `result` to `number` only for tools that return a single short, non-sensitive decimal number. Arbitrary server replies are never spoken.
- The server starts after confirmation and ends after one call. Check the effect before retrying a failed or interrupted request. A timeout does not reverse earlier changes.
- Skill listings cannot add tools. Register each tool locally. Removing its entry disables future use.

The offline tests use a temporary MCP server. They leave your settings and drafts untouched.
