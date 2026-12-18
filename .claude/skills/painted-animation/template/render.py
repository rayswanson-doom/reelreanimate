"""Render this project. Same flags as before (--sheet, --strip, --stills, --frames, --encode, --clip, --png ...), now pure Python:
    python render.py --sheet=0,1,2 --out=out/sheet.jpg
    python render.py --clip --out=out/video.mp4
The renderer itself lives in the app (src/render.py); this file only finds it. Run it with the app's Python (`reelpy render.py ...`)."""
import os, sys
here = os.path.dirname(os.path.abspath(__file__))
d = here
for _ in range(8):   # projects live under <workspace>/projects/<id>/build/..., the app code under <workspace>/src
    if os.path.isfile(os.path.join(d, "src", "render.py")):
        sys.path.insert(0, d)
        break
    d = os.path.dirname(d)
from src.render import main

if __name__ == "__main__":
    if not any(a.startswith("--project") for a in sys.argv[1:]):
        sys.argv.append("--project=" + here)
    sys.exit(main())
