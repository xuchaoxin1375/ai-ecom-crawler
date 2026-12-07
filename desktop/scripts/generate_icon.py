# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=11,<13"]
# ///
"""生成应用图标（桌面 PNG／ICO 与 WebUI favicon）。

用法：
    uv run desktop/scripts/generate_icon.py

输出：
    desktop/build/icon.png
    desktop/build/icon.ico
    desktop/resources/icon.png
    app/frontend/public/favicon.svg

桌面壳使用完整蜘蛛／蛛网图标；WebUI 产物改成 32×32 线描蜘蛛（无底色），
并加一层只在深色标签栏显形的白色外轮廓，保证 favicon 和页眉品牌块在 28–32px
下不糊成一团。后端只提供 `/favicon.svg` 一个静态图标入口，不额外生成 Web PNG。
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 1024
OUTER = 32
RADIUS = 228
BG_TOP = (17, 28, 51, 255)
BG_BOTTOM = (7, 11, 20, 255)
BORDER = (30, 41, 59, 255)
ACCENT = (34, 211, 238, 255)
WEB = (34, 211, 238, 132)
FOREGROUND = (248, 250, 252, 255)

CENTER = (SIZE // 2, 520)
WEB_ANGLES = [math.radians(22.5 + 45 * index) for index in range(8)]
LEGS = [
    [(476, 462), (394, 370), (292, 322)],
    [(462, 500), (368, 438), (246, 438)],
    [(462, 548), (368, 612), (252, 632)],
    [(476, 586), (398, 670), (322, 726)],
]


def vertical_gradient(size: int, top: tuple[int, int, int, int], bottom: tuple[int, int, int, int]) -> Image.Image:
    image = Image.new("RGBA", (size, size))
    pixels = image.load()
    for y in range(size):
        t = y / max(size - 1, 1)
        color = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(4))
        for x in range(size):
            pixels[x, y] = color
    return image


def radial_glow(size: int, center: tuple[int, int], radius: int) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pixels = image.load()
    cx, cy = center
    for y in range(max(0, cy - radius), min(size, cy + radius)):
        for x in range(max(0, cx - radius), min(size, cx + radius)):
            distance = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            if distance >= radius:
                continue
            alpha = round(42 * (1 - distance / radius) ** 2)
            pixels[x, y] = (*ACCENT[:3], alpha)
    return image


def polyline(draw: ImageDraw.ImageDraw, points: list[tuple[float, float]], width: int, fill: tuple[int, int, int, int]) -> None:
    draw.line(points, fill=fill, width=width)
    radius = width / 2
    for x, y in points:
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=fill)


def catmull_rom(points: list[tuple[float, float]], steps: int = 28) -> list[tuple[float, float]]:
    """让肢体通过关节点，并在关节处保持平滑弯曲。"""
    if len(points) < 2:
        return points
    extended = [
        (2 * points[0][0] - points[1][0], 2 * points[0][1] - points[1][1]),
        *points,
        (2 * points[-1][0] - points[-2][0], 2 * points[-1][1] - points[-2][1]),
    ]
    result: list[tuple[float, float]] = []
    for index in range(len(extended) - 3):
        p0, p1, p2, p3 = extended[index : index + 4]
        for step in range(steps):
            t = step / steps
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                2 * p1[0]
                + (-p0[0] + p2[0]) * t
                + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                2 * p1[1]
                + (-p0[1] + p2[1]) * t
                + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3
            )
            result.append((x, y))
    result.append(points[-1])
    return result


WEB_LEG_PATHS = [
    "M13.6 12.4 C11.2 10.6 9.6 8.2 9.2 5.4",
    "M13.2 14.4 C10.4 13.8 7.6 12.2 6.0 9.6",
    "M13.0 16.6 C9.6 16.8 6.8 15.8 4.6 13.4",
    "M13.4 18.6 C10.2 19.8 7.8 22.0 6.6 24.6",
    "M18.4 12.4 C20.8 10.6 22.4 8.2 22.8 5.4",
    "M18.8 14.4 C21.6 13.8 24.4 12.2 26.0 9.6",
    "M19.0 16.6 C22.4 16.8 25.2 15.8 27.4 13.4",
    "M18.6 18.6 C21.8 19.8 24.2 22.0 25.4 24.6",
]
WEB_BODY = (16, 20.6, 3.6, 4.6)
WEB_HEAD = (16, 12.4, 2.4)
WEB_DOT = (16, 20.4, 1.4)
WEB_STROKE = 2.2
WEB_HALO = 0.9


def web_svg() -> str:
    """生成 WebUI 线描蜘蛛 favicon。

    32×32 网格、无底色。腿和身体先描一层白色外轮廓：白色侧栏里看不见，
    深色浏览器标签栏上仍能保住对比。桌面图标继续使用完整蜘蛛／蛛网。
    """
    legs = "\n      ".join(f'<path d="{path}" />' for path in WEB_LEG_PATHS)
    body_x, body_y, body_rx, body_ry = WEB_BODY
    head_x, head_y, head_r = WEB_HEAD
    dot_x, dot_y, dot_r = WEB_DOT
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <g fill="none" stroke="#ffffff" stroke-width="{WEB_STROKE + WEB_HALO * 2:.1f}" stroke-linecap="round" stroke-linejoin="round">
      {legs}
  </g>
  <ellipse cx="{body_x}" cy="{body_y}" rx="{body_rx + WEB_HALO:.1f}" ry="{body_ry + WEB_HALO:.1f}" fill="#ffffff" />
  <circle cx="{head_x}" cy="{head_y}" r="{head_r + WEB_HALO:.1f}" fill="#ffffff" />
  <g fill="none" stroke="#1a1d19" stroke-width="{WEB_STROKE:.1f}" stroke-linecap="round" stroke-linejoin="round">
      {legs}
  </g>
  <ellipse cx="{body_x}" cy="{body_y}" rx="{body_rx}" ry="{body_ry}" fill="#1a1d19" />
  <circle cx="{head_x}" cy="{head_y}" r="{head_r}" fill="#1a1d19" />
  <circle cx="{dot_x}" cy="{dot_y}" r="{dot_r}" fill="#22d3ee" />
</svg>
"""


def write_web_favicon(public: Path) -> None:
    public.mkdir(parents=True, exist_ok=True)
    (public / "favicon.svg").write_text(web_svg(), encoding="utf-8", newline="\n")


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    public = Path(__file__).resolve().parents[2] / "app" / "frontend" / "public"
    build = root / "build"
    resources = root / "resources"
    build.mkdir(parents=True, exist_ok=True)
    resources.mkdir(parents=True, exist_ok=True)

    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (OUTER, OUTER, SIZE - OUTER, SIZE - OUTER),
        radius=RADIUS,
        fill=255,
    )

    background = vertical_gradient(SIZE, BG_TOP, BG_BOTTOM)
    canvas.alpha_composite(Image.composite(background, Image.new("RGBA", (SIZE, SIZE)), mask))

    glow = radial_glow(SIZE, (SIZE // 2, 430), 460)
    glow.putalpha(Image.composite(glow.getchannel("A"), Image.new("L", (SIZE, SIZE), 0), mask))
    canvas.alpha_composite(glow)

    draw = ImageDraw.Draw(canvas)

    draw.rounded_rectangle(
        (OUTER, OUTER, SIZE - OUTER, SIZE - OUTER),
        radius=RADIUS,
        outline=BORDER,
        width=10,
    )

    center_x, center_y = CENTER

    web = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    web_draw = ImageDraw.Draw(web)
    for angle in WEB_ANGLES:
        web_draw.line(
            [
                (center_x, center_y),
                (center_x + math.cos(angle) * 430, center_y + math.sin(angle) * 430),
            ],
            fill=WEB,
            width=12,
        )
    for radius in (150, 280, 400):
        ring = [
            (
                center_x + math.cos(angle) * radius,
                center_y + math.sin(angle) * radius,
            )
            for angle in WEB_ANGLES
        ]
        web_draw.line(ring + [ring[0]], fill=WEB, width=12, joint="curve")
    canvas.alpha_composite(web)

    leg_width = 34
    for points in LEGS:
        polyline(draw, catmull_rom(points), leg_width, FOREGROUND)
        mirrored = [(SIZE - x, y) for x, y in points]
        polyline(draw, catmull_rom(mirrored), leg_width, FOREGROUND)

    draw.ellipse((444, 468, 580, 628), fill=FOREGROUND)
    draw.ellipse((472, 398, 552, 482), fill=FOREGROUND)
    draw.ellipse((488, 430, 504, 446), fill=ACCENT)
    draw.ellipse((520, 430, 536, 446), fill=ACCENT)

    icon_512 = canvas.resize((512, 512), Image.Resampling.LANCZOS)
    icon_512.save(build / "icon.png", format="PNG")
    icon_512.save(resources / "icon.png", format="PNG")

    canvas.save(
        build / "icon.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )

    write_web_favicon(public)

    print(f"已生成 {build / 'icon.png'}")
    print(f"已生成 {build / 'icon.ico'}")
    print(f"已生成 {resources / 'icon.png'}")
    print(f"已生成 {public / 'favicon.svg'}")


if __name__ == "__main__":
    main()
