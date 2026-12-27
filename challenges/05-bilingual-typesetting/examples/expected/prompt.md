You are editing an existing scientific figure. Change ONLY the text of the listed labels.

- Case: demo-g04-001
- Target language version: 中英双语（中文在上、英文在下）
- Source image: demo_figure.svg
- Keep the canvas size, aspect ratio, colours, geometry, error bars, legends, tick marks,
  arrows and every relationship between elements exactly as they are.
- Do not add, remove or rearrange any graphic element. Do not change any label that is not listed.
- Copy the target strings character by character (including µ, °, ±, ×, ², ³, subscripts).
  Never paraphrase, abbreviate, translate beyond the given table, or drop a qualifier such as
  ±, n =, °C, %, 95% CI, scale bars and units.

## Labels to replace (old -> new)
L1: replace "Temprature (degC)" with "温度（°C） / Temperature (°C)"
    - line break after: Temperature (°C)
    - font size: about 16.0 px (keep the ORIGINAL font family)
    - anchor/position: keep it on the bottom axis of its element
L2: replace "Rate (umol/min)" with "速率（µmol/min） / Rate (µmol/min)"
    - line break after: Rate (µmol/min)
    - font size: about 16.0 px (keep the ORIGINAL font family)
    - anchor/position: keep it on the left axis of its element
L3: replace "k = 0.42 +/- 0.03 /min" with "k = 0.42 ± 0.03 min⁻¹ / k = 0.42 ± 0.03 min⁻¹"
    - line break after: k = 0.42 ± 0.03 min⁻¹
    - font size: about 16.0 px (keep the ORIGINAL font family)
    - anchor/position: keep it on the inside top-left of its element
L4: replace "n=12, p<0.05" with "n = 12，p < 0.05 / n = 12, p < 0.05"
    - line break after: n = 12, p < 0.05
    - font size: about 16.0 px (keep the ORIGINAL font family)
    - anchor/position: keep it on the inside top-right of its element

## Bilingual rule (only when the target is zh-en)
- Chinese line first, English line second, same font size, line spacing about 1.2x.
- Keep both lines horizontally aligned to the same anchor as the original label.

## Output
- One image, same dimensions and aspect ratio as the input, high resolution (>= 2x the
  original pixel size if the model supports super-resolution without changing the layout).
- No extra borders, watermarks, captions or legend changes.
- Minimum font size: 12 px; never below 70% of the original.