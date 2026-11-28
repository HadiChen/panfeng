#!/usr/bin/env python3
"""由 public/favicon.svg 生成浏览器图标产物。

图形的唯一真源是 favicon.svg，本脚本只做栅格化与容器封装，不另定义图形。
产物已经提交进仓库，只有改了 favicon.svg 才需要重跑：

    python3 web/scripts/generate-favicon.py

依赖：
  - rsvg-convert（librsvg，macOS: brew install librsvg）
  - Pillow（仅用于给 apple-touch-icon 铺不透明底色）
  ICO 容器由标准库手写，把各尺寸的 PNG 帧直接封进去（Vista 之后全平台支持），
  这样每个尺寸都可以单独渲染，避免把 256px 硬缩成 16px 糊成一团。
"""

from __future__ import annotations

import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

WEB_ROOT = Path(__file__).resolve().parents[1]
PUBLIC = WEB_ROOT / "public"
SVG = PUBLIC / "favicon.svg"
ICO = PUBLIC / "favicon.ico"
APPLE_TOUCH = PUBLIC / "apple-touch-icon.png"

ICO_SIZES = (16, 32, 48, 64, 128, 256)
APPLE_TOUCH_SIZE = 180
BG = "#17332f"


def require_dependencies() -> None:
    if shutil.which("rsvg-convert") is None:
        raise SystemExit("缺少 rsvg-convert：brew install librsvg")
    try:
        import PIL  # noqa: F401
    except ImportError as exc:
        raise SystemExit("缺少 Pillow：pip install Pillow") from exc


def render(svg: Path, size: int, dest: Path) -> bytes:
    subprocess.run(
        [
            "rsvg-convert",
            "--width",
            str(size),
            "--height",
            str(size),
            "--output",
            str(dest),
            str(svg),
        ],
        check=True,
    )
    data = dest.read_bytes()
    # ICO 帧按 32bpp RGBA 声明，先确认渲染器确实给出 8bit RGBA，避免以后换工具静默出错。
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"{dest} 不是 PNG")
    width, height, bit_depth, color_type = struct.unpack(">IIBB", data[16:26])
    if (width, height, bit_depth, color_type) != (size, size, 8, 6):
        raise SystemExit(f"{dest} 不是 {size}x{size} 的 8bit RGBA PNG")
    return data


def write_ico(frames: list[tuple[int, bytes]]) -> None:
    """ICONDIR + N×ICONDIRENTRY + N×PNG 帧。宽高字段 0 表示 256。"""
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries: list[bytes] = []
    for size, data in frames:
        dimension = 0 if size >= 256 else size
        entries.append(
            struct.pack(
                "<BBBBHHII",
                dimension,
                dimension,
                0,
                0,
                1,  # planes
                32,  # bit count (RGBA)
                len(data),
                offset,
            )
        )
        offset += len(data)
    ICO.write_bytes(header + b"".join(entries) + b"".join(data for _, data in frames))


def write_apple_touch(tmp: Path) -> None:
    """iOS 会把透明像素涂黑，所以主屏图标单独铺一层夜绿实底（系统自己会加圆角）。"""
    from PIL import Image

    rendered = tmp / "touch-raw.png"
    render(SVG, APPLE_TOUCH_SIZE, rendered)
    icon = Image.open(rendered).convert("RGBA")
    background = Image.new("RGBA", icon.size, BG)
    background.alpha_composite(icon)
    background.convert("RGB").save(APPLE_TOUCH, format="PNG", optimize=True)


def main() -> None:
    require_dependencies()
    if not SVG.is_file():
        raise SystemExit(f"缺少图形源 {SVG}")
    with tempfile.TemporaryDirectory(prefix="panfeng-favicon-") as directory:
        tmp = Path(directory)
        frames = [
            (size, render(SVG, size, tmp / f"favicon-{size}.png")) for size in ICO_SIZES
        ]
        write_ico(frames)
        write_apple_touch(tmp)
    print(
        f"已生成 {ICO.relative_to(WEB_ROOT)}（{'/'.join(str(s) for s in ICO_SIZES)}）"
    )
    print(
        f"已生成 {APPLE_TOUCH.relative_to(WEB_ROOT)}（{APPLE_TOUCH_SIZE}px 不透明底）"
    )


if __name__ == "__main__":
    main()
