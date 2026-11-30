"""Filter FFmpeg per shot: crop 9:16, Ken Burns, efek stop motion, color grade brand."""

from __future__ import annotations

import math

from ..config import Grade


def shot_filter(*, W: int, H: int, fps: int, index: int, duration: float, stop_motion: bool,
                stop_motion_fps: int = 12, jitter_px: int = 3, grade: Grade | None = None,
                kind: str = "video", punch_in: float = 0.0, whip_in: bool = False,
                whip_out: bool = False) -> str:
    f = stop_motion_fps if stop_motion else fps
    frames = max(2, math.ceil(duration * f) + 1)
    z0, z1 = 1.04, (1.16 if kind == "image" else 1.10)
    step = (z1 - z0) / frames
    # variasi gerak kamera supaya shot berurutan tidak terasa sama
    zoom = f"{z0}+{step:.6f}*on" if index % 2 == 0 else f"{z1}-{step:.6f}*on"
    if punch_in > 0:
        # zoom kejut di awal shot yang mereda (ease-out kuadrat) dalam ~0,3 detik
        n = max(2, round(0.3 * f))
        zoom = f"({zoom})*(1+{punch_in:.3f}*pow(max(0\\,1-on/{n})\\,2))"
    pan = index % 3
    cx = "iw/2-(iw/zoom/2)"
    cy = "ih/2-(ih/zoom/2)"
    if pan == 1:
        cx = f"(iw-iw/zoom)*on/{frames}"
    elif pan == 2:
        cy = f"(ih-ih/zoom)*(1-on/{frames})"
    if stop_motion and jitter_px:
        # jitter kecil per frame (frame di-hold 12 fps) = kesan dianimasikan tangan
        cx += f"+{jitter_px}*sin(on*12.9898+{index})"
        cy += f"+{jitter_px}*cos(on*78.233+{index})"

    chain = [f"scale={W}:{H}:force_original_aspect_ratio=increase", f"crop={W}:{H}", "setsar=1"]
    if stop_motion:
        chain.append(f"fps={f}")
    chain.append(f"zoompan=z='{zoom}':x='{cx}':y='{cy}':d=1:s={W}x{H}:fps={f}")
    if grade:
        chain.append(f"eq=saturation={grade.saturation}:contrast={grade.contrast}")
        if grade.vignette:
            chain.append("vignette=angle=PI/5")
        if grade.grain:
            chain.append(f"noise=alls={grade.grain}:allf=t")
    chain.append(f"fps={fps}")
    whip = whip_frames(fps, duration, whip_in, whip_out)
    if whip:
        # potongan "whip": blur horizontal beberapa frame di sekitar cut + kilat tipis saat masuk
        chain.append(f"avgblur=sizeX={max(4, W // 30)}:sizeY=1:enable='{whip}'")
        if whip_in:
            chain.append("eq=brightness=0.12:enable='lt(n\\,2)'")
    chain.append("format=yuv420p")
    return ",".join(chain)


def whip_frames(fps: int, duration: float, whip_in: bool, whip_out: bool) -> str:
    """Ekspresi `enable` (indeks frame n) untuk frame yang di-blur di awal/akhir shot."""
    k = max(1, round(0.1 * fps))
    total = round(duration * fps)
    parts = []
    if whip_in:
        parts.append(f"lt(n\\,{k})")
    if whip_out:
        parts.append(f"gte(n\\,{max(0, total - k)})")
    return "+".join(parts)
