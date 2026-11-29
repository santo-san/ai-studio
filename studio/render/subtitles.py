"""Membangun file ASS: subtitle karaoke per kata, hook, watermark, CTA, dan cover.

Semua ukuran di brand.yaml dirancang untuk lebar 1080 px dan diskalakan otomatis.
Teks penting selalu berada di dalam safe zone 9:16 (lihat brand.safe_zone).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..config import Brand
from ..models import Script, VoiceResult, WordTiming

_PUNCT_END = (".", "!", "?")
_PUNCT_SOFT = (",", ";", ":")


def ass_color(hex_rgb: str, alpha: float = 0.0) -> str:
    """'#RRGGBB' + alpha (0 = opak, 1 = transparan) -> '&HAABBGGRR'."""
    h = hex_rgb.lstrip("#")
    if len(h) != 6:
        raise ValueError(f"Warna tidak valid: {hex_rgb}")
    r, g, b = h[0:2], h[2:4], h[4:6]
    a = int(round(max(0.0, min(1.0, alpha)) * 255))
    return f"&H{a:02X}{b}{g}{r}".upper()


def ass_time(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def ass_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", " ")


def norm_word(w: str) -> str:
    return re.sub(r"[^\w]", "", w.lower())


def chunk_words(words: list[WordTiming], max_words: int, max_chars: int) -> list[list[WordTiming]]:
    """Kelompokkan kata jadi baris pendek (3-5 kata) yang pecah di batas adegan & tanda baca."""
    chunks: list[list[WordTiming]] = []
    cur: list[WordTiming] = []
    for w in words:
        if cur:
            text_len = len(" ".join(x.text for x in cur + [w]))
            prev = cur[-1]
            if (w.scene != prev.scene or len(cur) >= max_words or text_len > max_chars
                    or prev.text.endswith(_PUNCT_END)
                    or (prev.text.endswith(_PUNCT_SOFT) and len(cur) >= 2)):
                chunks.append(cur)
                cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    return chunks


@dataclass
class Layout:
    W: int
    H: int
    k: float          # skala relatif terhadap 1080
    left: int
    right: int        # margin kanan (px)
    top: int
    bottom: int
    cx: int           # pusat horizontal area aman

    @classmethod
    def of(cls, brand: Brand, W: int, H: int) -> "Layout":
        sz = brand.safe_zone
        left, right = int(W * sz.left_pct / 100), int(W * sz.right_pct / 100)
        return cls(W, H, W / 1080, left, right, int(H * sz.top_pct / 100), int(H * sz.bottom_pct / 100),
                   int((left + (W - right)) / 2))

    def px(self, v: float) -> int:
        return max(1, int(round(v * self.k)))


def _header(brand: Brand, L: Layout) -> str:
    c = brand.colors
    st = brand.subtitle
    body, head = brand.fonts["body"].family, brand.fonts["heading"].family
    sub_margin_v = int(L.H * (1 - st.position_y_pct / 100))
    styles = [
        # Name, Font, Size, Primary, Secondary, Outline, Back, Bold, Italic, U, S, ScX, ScY, Sp, Ang,
        # BorderStyle, Outline, Shadow, Align, ML, MR, MV, Enc
        f"Style: Sub,{body},{L.px(st.font_size)},{ass_color(c.text)},{ass_color(c.accent)},"
        f"{ass_color(c.outline)},{ass_color(c.outline, 0.45)},-1,0,0,0,100,100,0,0,1,"
        f"{L.px(st.outline)},{L.px(st.shadow)},2,{L.left},{L.right},{sub_margin_v},1",
        f"Style: Hook,{head},{L.px(brand.hook.font_size)},{ass_color(c.text)},{ass_color(c.accent)},"
        f"{ass_color(c.primary)},{ass_color(c.outline, 0.3)},-1,0,0,0,100,100,0,0,3,"
        f"{L.px(18)},0,5,{L.left},{L.right},0,1",
        f"Style: CTA,{head},{L.px(64)},{ass_color(c.outline)},{ass_color(c.text)},"
        f"{ass_color(c.accent)},{ass_color(c.outline, 0.3)},-1,0,0,0,100,100,0,0,3,"
        f"{L.px(16)},0,5,{L.left},{L.right},0,1",
        f"Style: Brand,{body},{L.px(brand.watermark.font_size)},{ass_color(c.text, 1 - brand.watermark.opacity)},"
        f"{ass_color(c.text)},{ass_color(c.outline, 0.5)},{ass_color(c.outline, 1)},-1,0,0,0,100,100,0,0,1,"
        f"{L.px(3)},0,7,{L.left},{L.right},0,1",
        f"Style: Badge,{head},{L.px(40)},{ass_color(c.outline)},{ass_color(c.text)},"
        f"{ass_color(c.accent)},{ass_color(c.outline, 0.4)},-1,0,0,0,100,100,1,0,3,"
        f"{L.px(10)},0,7,{L.left},{L.right},0,1",
        f"Style: Number,{head},{L.px(170)},{ass_color(c.accent)},{ass_color(c.text)},"
        f"{ass_color(c.outline)},{ass_color(c.outline, 0.3)},-1,0,0,0,100,100,0,0,1,"
        f"{L.px(12)},{L.px(6)},5,{L.left},{L.right},0,1",
        f"Style: Cover,{head},{L.px(brand.cover.font_size)},{ass_color(c.text)},{ass_color(c.accent)},"
        f"{ass_color(c.outline)},{ass_color(c.outline, 0.3)},-1,0,0,0,100,100,0,0,1,"
        f"{L.px(12)},{L.px(6)},5,{L.left},{L.right},0,1",
    ]
    return "\n".join([
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {L.W}", f"PlayResY: {L.H}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        *styles, "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ])


def _dialogue(layer: int, start: float, end: float, style: str, text: str) -> str:
    return f"Dialogue: {layer},{ass_time(start)},{ass_time(end)},{style},,0,0,0,,{text}"


def keyword_set(script: Script) -> dict[int, set[str]]:
    out: dict[int, set[str]] = {}
    for i, sc in enumerate(script.scenes):
        out[i] = {norm_word(t) for kw in sc.on_screen_keywords for t in kw.split() if norm_word(t)}
    return out


def subtitle_events(voice: VoiceResult, script: Script, brand: Brand) -> list[str]:
    st = brand.subtitle
    accent = ass_color(brand.colors.accent)
    kws = keyword_set(script)
    events = []
    chunks = chunk_words(voice.words, st.max_words_per_line, st.max_chars_per_line)
    for ci, chunk in enumerate(chunks):
        next_start = chunks[ci + 1][0].start if ci + 1 < len(chunks) else voice.duration + 0.3
        chunk_end = min(chunk[-1].end + 0.35, next_start)
        for wi, active in enumerate(chunk):
            start = active.start if wi else min(active.start, chunk[0].start)
            end = chunk[wi + 1].start if wi + 1 < len(chunk) else chunk_end
            if end <= start:
                continue
            parts = []
            for w in chunk:
                t = ass_escape(w.text)
                is_kw = norm_word(w.text) in kws.get(w.scene, set())
                if w is active:
                    s = st.active_scale
                    parts.append(f"{{\\c{accent}\\fscx{s - 12}\\fscy{s - 12}\\t(0,90,\\fscx{s}\\fscy{s})}}{t}{{\\r}}")
                elif is_kw:
                    parts.append(f"{{\\c{accent}}}{t}{{\\r}}")
                else:
                    parts.append(t)
            events.append(_dialogue(1, start, end, "Sub", " ".join(parts)))
    return events


def template_events(voice: VoiceResult, script: Script, L: Layout, total: float,
                    label: str = "", list_badges: bool = False) -> list[str]:
    ev = []
    if label:
        ev.append(_dialogue(0, 0, total, "Badge",
                            f"{{\\an7\\pos({L.left},{L.top + L.px(64)})}}{ass_escape(label)}"))
    if list_badges:
        y = int(L.H * 0.20)
        for sc, timing in zip(script.scenes, voice.scenes):
            if sc.list_number > 0:
                ev.append(_dialogue(3, timing.start, timing.end, "Number",
                                    f"{{\\an5\\pos({L.cx},{y})\\fscx70\\fscy70\\t(0,150,\\fscx100\\fscy100)}}"
                                    f"#{sc.list_number}"))
    return ev


def build_video_ass(voice: VoiceResult, script: Script, brand: Brand, W: int, H: int,
                    total: float, with_text_watermark: bool = True, label: str = "",
                    list_badges: bool = False) -> str:
    L = Layout.of(brand, W, H)
    ev: list[str] = template_events(voice, script, L, total, label, list_badges)
    if with_text_watermark and brand.watermark.text:
        ev.append(_dialogue(0, 0, total, "Brand",
                            f"{{\\an7\\pos({L.left},{L.top + L.px(10)})}}{ass_escape(brand.watermark.text)}"))
    hook_y = int(H * brand.hook.position_y_pct / 100)
    hook_end = min(brand.hook.seconds, total)
    ev.append(_dialogue(2, 0, hook_end, "Hook",
                        f"{{\\an5\\pos({L.cx},{hook_y})\\fad(0,220)\\fscx80\\fscy80\\t(0,160,\\fscx100\\fscy100)}}"
                        f"{ass_escape(script.hook_on_screen.upper())}"))
    cta_start = max(total - brand.outro.seconds, hook_end)
    ev.append(_dialogue(2, cta_start, total, "CTA",
                        f"{{\\an5\\pos({L.cx},{hook_y})\\fad(200,0)\\fscx85\\fscy85\\t(0,180,\\fscx100\\fscy100)}}"
                        f"{ass_escape(brand.outro.cta_text)}"))
    ev.extend(subtitle_events(voice, script, brand))
    return _header(brand, L) + "\n" + "\n".join(ev) + "\n"


def build_cover_ass(text: str, brand: Brand, W: int, H: int) -> str:
    """Cover/thumbnail: 2-5 kata besar; kata berhuruf kapital (atau kata terakhir) diberi warna aksen."""
    L = Layout.of(brand, W, H)
    accent = ass_color(brand.colors.accent)
    words = text.split()
    caps = [w for w in words if w.isupper() and len(norm_word(w)) > 1]
    parts = []
    for i, w in enumerate(words):
        hl = (w in caps) if caps else (i == len(words) - 1)
        t = ass_escape(w.upper())
        parts.append(f"{{\\c{accent}}}{t}{{\\r}}" if hl else t)
    y = int(H * brand.cover.position_y_pct / 100)
    ev = [_dialogue(1, 0, 3600, "Cover", f"{{\\an5\\pos({L.cx},{y})}}" + " ".join(parts))]
    if brand.watermark.text:
        ev.append(_dialogue(0, 0, 3600, "Brand",
                            f"{{\\an7\\pos({L.left},{L.top + L.px(10)})}}{ass_escape(brand.watermark.text)}"))
    return _header(brand, L) + "\n" + "\n".join(ev) + "\n"
