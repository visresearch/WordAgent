# Models & LLM Parameters

WordAgent requires an LLM service that supports **Tool Calling**. Your API keys, Base URLs, and model configurations are stored locally and are never uploaded to WordAgent servers.

## Provider Examples

| Provider | Example Model | Console URL |
|---|---|---|
| DeepSeek Official | DeepSeek V4 Pro | [platform.deepseek.com](https://platform.deepseek.com/) |
| Alibaba Cloud Bailian | Qwen 3.6 Plus | [bailian.console.aliyun.com](https://bailian.console.aliyun.com/) |
| OpenRouter | Various OpenAI-compatible models | [openrouter.ai](https://openrouter.ai/) |

The selected model must support Tool Calling. Displayed model names and IDs vary across providers; always refer to your provider console and the result of **Fetch model list**.

## Configuring DeepSeek V4 Pro

Using **DeepSeek V4 Pro via the official DeepSeek API** as an example:

1. Start the WordAgent backend and open the WordAgent task pane in WPS Writer or Microsoft Word.
2. Go to **Settings → Models → Add provider**.
3. Fill in the provider fields:
   - **Name**: `DeepSeek`
   - **API Key**: your API key from the [DeepSeek Platform](https://platform.deepseek.com/api_keys)
   - **Base URL**: `https://api.deepseek.com`
   - **API Type**: select **OpenAI compatible**
4. Click **Fetch model list**.
5. Locate **DeepSeek V4 Pro** in the returned list, add it, and toggle it on.
6. Click **Save settings** at the bottom of the page.
7. Return to the chat tab and select `DeepSeek / DeepSeek V4 Pro` from the model dropdown.

![Model settings page](/model_setting.png)

::: tip Use the official endpoint
Create your API key on the official DeepSeek platform and use `https://api.deepseek.com` as the Base URL. No third-party relay is required.
:::

## Configuring Other Models

Other OpenAI-compatible providers follow the same workflow—simply replace the name, API key, Base URL, and model. Select the API type supported by your provider:

- **OpenAI compatible (Chat)** uses `/v1/chat/completions` for DeepSeek, Qwen, and similar providers.
- **OpenAI Responses** uses `/v1/responses` for OpenAI/Codex services or proxies that support it. If a proxy has trouble translating image or tool requests, try the other protocol and test the connection.
- **Anthropic** uses the native Claude Messages API.

The connection test and actual model requests use the same selected protocol.

## Edit LLM Model Parameters {#llm-model-parameters}

In **Settings → Models**, expand a provider and click the gear icon next to an added model to edit its parameters. The parameter dialog opens inline over the settings view and returns to the previous view once closed.

![Edit LLM Model Parameters](/model_config.png)

| Parameter | Default | Description |
|---|---|---|
| **Temperature** | `0.5` | Controls output randomness (`0–2`). Higher values produce more varied output. Adjustable via slider or numeric input. |
| **Top-p** | `1` | Nucleus sampling parameter (`0–1`) controlling cumulative probability mass. Adjustable via slider or numeric input. |
| **Max Tokens** | `8192` | Maximum output tokens per generation (positive integer; leave blank to default to `8192`). |
| **Reasoning Effort** | `medium` | Controls reasoning intensity: `none`, `minimal`, `low`, `medium`, `high`, or `xhigh` (supported levels depend on the model). |

Click **Confirm** in the dialog, then click **Save settings** at the bottom of the settings page. Clicking **Cancel**, the close icon, or pressing `Esc` discards unconfirmed edits in the dialog.

Parameters are saved per `(provider, model)` pair. Built-in Agent / Ask chats use the parameters of the currently selected model and switch automatically when you change models. Temperature is managed exclusively here; global prompts, quick templates, and long-term memory are managed under [Personalization](./personalization). Custom context-window sizing is not currently exposed.

The legacy "Enable thinking" toggle in the chat input bar has been removed—reasoning is now governed by **Reasoning Effort**. Setting `none` asks the backend to disable reasoning according to each provider's protocol (models with fixed reasoning modes may reject `none`). Some reasoning models also restrict Temperature or Top-p; effective behavior depends on provider support.

## Troubleshooting: No Models Appear

- Check that your API key and Base URL contain no stray spaces.
- Ensure the Base URL is the API endpoint rather than the provider's marketing homepage.
- After clicking **Fetch model list**, remember to add the model to **Added models** and enable it.
- Save settings and return to the chat page to refresh the model dropdown.
- If a provider does not expose a model-listing endpoint, verify its API protocol and documentation.
