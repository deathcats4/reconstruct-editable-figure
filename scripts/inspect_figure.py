import argparse, json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image

p = argparse.ArgumentParser(description="Inspect a raster reference figure.")
p.add_argument("image")
p.add_argument("--colors", type=int, default=10, help="Number of dominant colors")
args = p.parse_args()

im = Image.open(args.image).convert("RGB")
rgb = np.array(im)
h, w = rgb.shape[:2]
small = cv2.resize(rgb, (min(w, 320), max(1, int(h * min(w,320)/w))), interpolation=cv2.INTER_AREA)
px = small.reshape(-1, 3).astype(np.float32)
K = max(2, min(args.colors, 16, len(px)))
criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.5)
_, labels, centers = cv2.kmeans(px, K, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
counts = np.bincount(labels.ravel(), minlength=K)
order = np.argsort(counts)[::-1]
colors = []
for i in order:
    c = np.clip(np.round(centers[i]), 0, 255).astype(int)
    colors.append({"rgb": c.tolist(), "hex": "#%02x%02x%02x" % tuple(c), "fraction": float(counts[i]/counts.sum())})
print(json.dumps({"path": str(Path(args.image)), "width": w, "height": h, "aspect_ratio": w/h, "dominant_colors": colors}, indent=2))
