# Personalization

Manage **Custom Instructions** and **Long-Term Memory** in separate cards under **Settings → Personalization**. Shape the AI's writing style and tone with a global prompt and quick templates, and retain cross-session preferences via long-term memory. Temperature, Top-p, Max Tokens, and Reasoning Effort are configured per model under [Edit LLM Model Parameters](./api-config#llm-model-parameters).

## Custom Instructions

![Personalization settings](/user_config1.png)

Custom instructions act as a **global prompt** automatically injected at the start of every conversation so the AI follows your writing preferences.

### How to Configure

1. Open the Settings panel and switch to the **Personalization** tab.
2. Enter your preferences in the **Global prompt** text box.
3. Click **Save settings** to apply.

### Quick Templates

If you are unsure what to write, click a built-in quick template to fill in common style instructions immediately:

| Template | Description |
|---|---|
| **Academic writing** | Formal, rigorous academic style suited for papers and technical reports |
| **Creative writing** | Imaginative style suited for stories, essays, and creative copy |
| **Business documents** | Clear, concise professional style suited for emails, proposals, and reports |
| **Everyday communication** | Relaxed, friendly conversational style for daily writing |

Clicking a template populates the text box, and you can refine it further afterward.

Any existing text is replaced by the selected template. Click **Clear** to empty the field; remember to click **Save settings** at the bottom after clearing or editing to persist your changes.

### Example Instructions

```text
Answer concisely in English and avoid unnecessary filler.
```

```text
Focus on clear logical structure: keep each paragraph centered on one core point with natural transitions between paragraphs.
```

::: tip Tip
Keep custom instructions short and specific—overly long prompts can dilute priority. Aim for under 100 words.
:::

## Long-Term Memory {#long-term-memory}

The Long-Term Memory card is located under **Settings → Personalization**. Each line stores one memory entry in chronological order (oldest at the top, newest at the bottom). You can edit or delete entries manually, or tell the AI during chat what you want it to remember.

### Enable or Disable

1. Open **Settings → Personalization** and locate the **Long-term memory** card.
2. Toggle the **Enable long-term memory** switch.
3. Click **Save settings** at the bottom of the page for the change to take effect.

The toggle state is loaded from the backend and saved together with other settings. Flipping the toggle does not submit immediately, and turning it off does not delete existing memory entries.

### Editing Memory Entries

- After editing entries in the memory box, click **Save memory** inside the card.
- Click **Reload** to fetch the last saved memories and overwrite the text box.

**Save settings** persists configuration toggles, while **Save memory** persists the memory text itself—they are submitted independently. Only store preferences you want kept across sessions, and avoid putting sensitive data into long-term memory.
