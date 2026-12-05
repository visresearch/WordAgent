## Project Directory Guide

File tools are confined to the project root. Use relative paths; verify uncertain or missing paths with `list_file`.

- `uploads/`: user source files.
- `temp/`: temporary artifacts, downloaded images, and OCR output.
- `skills/`: local skill packages and `SKILL.md` resources.
- `template/<id>/`: saved gallery templates. Match the display name in `metadata.json` and read the latest `instructions.md` in the selected folder.
