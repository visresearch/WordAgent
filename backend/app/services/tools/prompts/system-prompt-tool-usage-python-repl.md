## Python_REPL Usage Policy

Keep computations short, deterministic and self-contained. Avoid network access, arbitrary file operations and long-running work.

- For curves or data plots, use NumPy, pandas, Matplotlib or Seaborn. Use the supplied data or function and interval. Ask for missing inputs when needed. Keep measured points in order and avoid inventing or smoothing values unless requested.
- Create a fresh figure with `fig, ax = plt.subplots()`, label axes and units, then call `print(save_chart(fig))`. This built-in saves and closes the figure. Do not call `plt.show()`, write to the working directory, or print image bytes.
- For document insertion, use the returned project-relative PNG path unchanged as a `generate_document` image run, e.g. `{"url":"temp/image_….png","width":360}`. Omit `text` and `height` to preserve the aspect ratio. Only report insertion after the editor confirms it.
