# Finding and using skills by voice

Moot can look up instructions in [skills.sh](https://skills.sh/), [Skillboy](https://vowful-lasso-j5p9.here.now/) and the local folders `~/.agents/skills` and `~/.codex/skills`. Local mode supports discovery. Choose a conversation provider to apply a manual.

1. Say “Find Skillboy skills for Apple design” or “Find skills for PDF”.
2. Say “Use the first one to explain how to merge PDFs”. Results stay available for two minutes. Stop clears the selection.
3. Check the source, repository, task and provider. Say “Confirm” or “Cancel”. An action proposed by the provider needs separate review.

You can also say “Use the PDF skill from skills.sh to name a library for merging PDFs”. For common creation requests, including presentations, spreadsheets and websites, Moot can suggest a skill based on a general topic.

Search sends the requested topic to the selected public catalog. Ask for a **local** skill to keep discovery on your Mac. Skillboy’s public index can take time to download. Moot caches that index for a day. It sends the task and up to 24,000 characters of the selected manual to the chosen provider after confirmation. Check the source before sharing a private local skill.

Moot reads the main SKILL.md file as guidance. It does not install packages, automatically run scripts from a catalog or grant a provider new permissions. Some skills depend on additional files, accounts, software or tools. See [voice tools](tools.md) to allow specific installed MCP tools separately.
