# metrics_spill.py
# Only one metric: Spill (raster)
# Returns % of user stroke pixels NOT covered by a dilated reference stroke.

from typing import Iterable, List, Tuple, Optional

Point = Tuple[float, float]
__all__ = ["spill_rate_raster"]

def spill_rate_raster(user_poly: List[Point],
                      ref_poly:  List[Point],
                      canvas_w: int, canvas_h: int,
                      tol_px: int = 3,
                      user_w: int = 2,
                      ref_w:  int = 2,
                      SS: int = 4) -> float:
    """
    % of the user's stroke pixels (width=user_w) that are NOT covered by
    the reference stroke rendered with width = ref_w + 2*tol_px.
    Rasterized with SS× supersampling for antialiasing.

    Returns NaN if Pillow/NumPy are unavailable.
    """
    try:
        from PIL import Image, ImageDraw
        import numpy as np
    except Exception:
        return float("nan")

    # Guard
    canvas_w = max(1, int(canvas_w))
    canvas_h = max(1, int(canvas_h))
    SS = max(1, int(SS))
    uw = max(1, int(round(SS * max(1, int(user_w)))))
    rw = max(1, int(round(SS * (max(1, int(ref_w)) + 2 * float(tol_px)))))

    W, H = canvas_w * SS, canvas_h * SS
    u_img = Image.new("L", (W, H), 0)
    r_img = Image.new("L", (W, H), 0)
    du, dr = ImageDraw.Draw(u_img), ImageDraw.Draw(r_img)

    def up(P: Iterable[Point]):
        for x, y in P:
            yield (int(round(x * SS)), int(round(y * SS)))

    if len(user_poly) >= 2:
        du.line(list(up(user_poly)), fill=255, width=uw, joint="curve")
    elif len(user_poly) == 1:
        x, y = next(up(user_poly))
        du.ellipse((x-uw//2, y-uw//2, x+uw//2, y+uw//2), fill=255)

    if len(ref_poly) >= 2:
        dr.line(list(up(ref_poly)), fill=255, width=rw, joint="curve")
    elif len(ref_poly) == 1:
        x, y = next(up(ref_poly))
        dr.ellipse((x-rw//2, y-rw//2, x+rw//2, y+rw//2), fill=255)

    U = (np.array(u_img, dtype=np.uint8) > 0)
    R = (np.array(r_img, dtype=np.uint8) > 0)

    user_pixels = int(U.sum())
    if user_pixels == 0:
        return 0.0

    covered = int((U & R).sum())
    spill = user_pixels - covered
    return 100.0 * spill / user_pixels
