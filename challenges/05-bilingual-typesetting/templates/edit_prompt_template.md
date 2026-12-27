# Edit prompt template (copy, fill, send to the image edit model)

You are editing an existing scientific figure. Change ONLY the text of the listed labels.

- Case: {{CASE_ID}}
- Target language version: {{LANGUAGE}}           # 中文（简体）/ English / 中英双语（中文在上、英文在下）
- Source image: {{SOURCE_IMAGE}}

Preservation rules (state these first, they matter most):
- Keep the canvas size, aspect ratio, colours, geometry, error bars, legends, tick marks,
  arrows and every relationship between elements exactly as they are.
- Do not add, remove or rearrange any graphic element.
- Do not change any label that is not listed below.
- Copy the target strings character by character, including µ (U+00B5), ° (U+00B0), ± (U+00B1),
  × (U+00D7), superscripts (⁻¹, ², ³) and subscripts (₂). Do not paraphrase, abbreviate,
  translate beyond the given table, or drop a qualifier (±, n =, °C, %, 95% CI, units).

## Labels to replace

{{#each label}}
- {{id}}: replace "{{old}}" with "{{new}}"
  - wrap: {{line1}} / {{line2}} / {{line3}}     # only where a break is really needed
  - font size: about {{font_px}} px, same family as the original
  - keep the anchor: {{side}}
{{/each}}

## Language rules

- `en`: English only, no CJK characters anywhere.
- `zh`: Chinese only; keep numerals, units and symbols as given.
- `zh-en`: Chinese line first, English line second, same font size, line spacing about 1.2×,
  both lines aligned to the original label anchor. A symbol-only label
  (e.g. "k = 0.42 ± 0.03 min⁻¹") stays on one line.

## Output

- One image, same pixel dimensions and aspect ratio as the input.
- No extra borders, watermarks, captions, legends or annotations.
- Minimum font size {{min_px}} px; never below 70% of the original label size.
