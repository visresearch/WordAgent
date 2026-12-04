# Skills Configuration

In the **Skills** tab of the Settings panel, you can manage local writing skills: upload ZIP archives, enable or disable skills, open a skill's folder, and remove skills you no longer need.

When a Skill is enabled, the agent automatically discovers and loads its rules on demand during chat, delivering more consistent output for specialized writing scenarios.

![Skill management page](/skill.png)

## What Is a Skill?

A Skill is a local directory of Markdown instruction files with `SKILL.md` as its main entry point:

- `SKILL.md`: defines the skill's name, description, and core rules.
- Additional `.md` files: optional reference material (methodologies, examples, glossaries, etc.).

WordAgent automatically scans `wence_data/project/skills` for folders containing `SKILL.md` and displays them in the Skills list.

When selected, the agent loads the full Markdown instructions without character truncation. Because very large skills still consume model context, keep only rules and references necessary for the task.

## Built-in Skills

Releases ship with a curated set of built-in Skills adapted for WordAgent. On first launch, built-in Skills are copied into your local skills directory and enabled by default. On software upgrades, bundled files are refreshed without resetting your enable/disable states or deleting extra files you added.

Built-in Skills can be disabled, but cannot be deleted from the Settings page (their delete button appears disabled).

## Uploading a Skill ZIP

1. Open Settings and switch to the **Skills** tab.
2. Click **Upload skill ZIP**.
3. Choose a local `.zip` archive.
4. Once uploaded, the list refreshes automatically.

### Archive Requirements

- Only `.zip` files are supported.
- The archive must contain **exactly one** `SKILL.md`.
- Matching for `SKILL.md` is case-insensitive (e.g., `skill.md` is also accepted).

If validation fails, you will see an error explaining that `SKILL.md` is missing or that multiple `SKILL.md` files were found.

### Naming & Overwrite Rules

- If `SKILL.md` is inside a subfolder, that subfolder's name becomes the Skill folder name.
- If `SKILL.md` is at the archive root, the ZIP filename is used as the Skill folder name.
- Uploads with a duplicate Skill name are blocked—delete the existing Skill first before re-uploading.

## Enabling / Disabling Skills

Each Skill has a toggle switch on the right:

- **Enabled**: available for the agent to discover and invoke.
- **Disabled**: kept locally on disk, excluded from agent context.

Newly uploaded Skills are enabled by default.

## Deleting a Skill

Click the delete icon on the right side of a Skill card to remove it:

- Built-in Skills cannot be deleted (you can toggle them off instead).
- Deleting a Skill removes its local folder and clears its saved toggle state.

## Opening a Skill Folder

Click the folder icon to the left of the delete button to open the Skill's directory in your system file explorer. After editing `SKILL.md`, start a new chat so the agent loads the updated rules.

## When Skills Are Invoked Automatically

When your request matches an enabled Skill's description, the agent loads the Skill's rules first and combines them with document tools to complete the writing task.

Examples:

- `Follow the writing-assistant skill rules to write a current news analysis report.`
- `Use the copywriting skill to rewrite this product marketing paragraph.`

![Skill execution example](/skill-example.png)

## Troubleshooting

### Upload Succeeded, but the Skill Does Not Appear

- Verify the archive contains exactly one `SKILL.md`.
- Confirm the file is a `.zip` archive (not `.rar` or `.7z`).
- Reopen the Settings panel to refresh the list.

### Skill Is Uploaded, but Not Triggering in Chat

- Verify the Skill's toggle switch is turned on.
- Explicitly mention the Skill name in your prompt.

### Why Does the Display Name Differ from the Folder Name?

The list displays the `name` field from `SKILL.md`'s YAML frontmatter when present, falling back to the folder name otherwise.

## Recommended Community Skills

You can browse ready-made Skills on the [ModelScope Skills Hub](https://www.modelscope.cn/skills) and GitHub:

| Skill Name | Description | Link |
|---|---|---|
| `writing-assistant-skill` | End-to-end editorial writing assistant from topic ideation to publication | https://github.com/Ceeon/writing-assistant-skill |
| `tangping-skill` | Playful "lying flat" skill that makes AI politely decline work | https://github.com/TreapGoGo/tangping-skill |
| `zhangxuefeng-skill` | Structured reasoning framework inspired by Zhang Xuefeng's commentary style | https://github.com/alchaincyf/zhangxuefeng-skill |
| `Humanizer-zh` | Chinese AI writing de-AI / humanizing style guide | https://github.com/op7418/Humanizer-zh |
| `skill-creator` | Create, refine, and evaluate custom Skills | https://www.modelscope.cn/skills/@anthropics/skill-creator |
| `ppt-master` | Convert Markdown outlines into PowerPoint presentations via LLMs | https://www.modelscope.cn/skills/@cyangzhou/ppt |
