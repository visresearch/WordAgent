Read a project file.

- `path`: relative file path; supports `path:24-25`.
- `start_line` / `end_line`: optional 1-based line range.
- Text returns numbered lines. Read archived templates from `template/<id>/document.json`. A request for the archived original returns the same snapshot. If it is missing or invalid, recapture the template in Word or WPS.
- Uploaded DOCX attachments are read by the connected Word or WPS editor. For other Word files or unsupported editors, use `read_document` with the file open in Word or WPS.
- PDF returns extracted text and requires the optional PDF plugin. If unavailable, ask the user to install wordagent-plugin-pdf from Settings > Plugins.
- Images return dimensions and OCR text when the OCR plugin is installed, otherwise an availability message.
