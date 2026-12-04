# Data Management

Clear cached files and chat history under **Settings → Data**. Long-term memory is managed separately under [Personalization](./personalization#long-term-memory).

## Clearing Cache

Document parsing, image processing, and file uploads generate cached files inside the project's `temp` and `uploads` directories. Click **Scan** to inspect file count and storage size, then click **Clear cache** to remove cached files—results appear directly on the page.

## Deleting All Data

The **Delete all data** button clears chat sessions and message history. Enter `DELETE` in the in-page confirmation dialog to proceed, or click **Cancel** to dismiss. If deletion fails, the error reason is shown along with a retry option.

This action does **not** reset API keys, providers, model parameters, Skills, plugins, or long-term memory. Cached files are managed independently via **Clear cache** above.
