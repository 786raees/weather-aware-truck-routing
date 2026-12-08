"""Quantise the rendered figures to <=256 colours (libimagequant) and recompress (oxipng).

Usage: uv run --no-project --with imagequant --with pyoxipng --with pillow \n    python docs/screenshots/tools/optimize.py "$SHOTS_DIR/out" docs/screenshots
"""
import sys
from pathlib import Path

import imagequant
import oxipng
from PIL import Image

NAMES = {
    'banner': 'hero-banner', 'overview-desktop': 'desktop-overview', 'trip-form-fields': 'trip-form-fields',
    'place-autocomplete': 'place-autocomplete', 'form-validation': 'form-validation',
    'heatmap-corridor': 'heatmap-corridor', 'heatmap-closeup': 'heatmap-closeup',
    'responsive-layouts': 'responsive-layouts', 'accessibility-fallbacks': 'accessibility-fallbacks',
}
src, dest = Path(sys.argv[1]), Path(sys.argv[2])
dest.mkdir(parents=True, exist_ok=True)
for name, out in NAMES.items():
    im = Image.open(src / f'{name}.png').convert('RGBA')
    q = imagequant.quantize_pil_image(im, dithering_level=1.0, max_colors=256, min_quality=70, max_quality=95)
    target = dest / f'{out}.png'
    q.save(target, optimize=True)
    oxipng.optimize(target, level=4, strip=oxipng.StripChunks.safe())
    kb = target.stat().st_size / 1024
    assert kb < 600, f'{target.name} is {kb:.0f} KB'
    print(f'{target.name:32} {im.width}x{im.height}  {kb:6.0f} KB')
