"""Capture static dashboard screenshots and a 4-scene HyperFrames promo GIF.

Targets the built Next.js app in ``web/`` on ``127.0.0.1:3210``, captures four
``1440x900`` PNG screenshots, renders a deterministic 4-scene ``1280x720``
@ 15 fps narrative promo sequence using seekable DOM overlays
(``window.__seek(t)``) plus live UI interactions, encodes an MP4, converts to
GIF via two-pass Lanczos palette filtering, and emits a 6-tile contact sheet.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import Page, sync_playwright

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = REPO_ROOT / "web"
SHOWCASE_DIR = REPO_ROOT / "assets" / "showcase"
TEMP_DIR = Path(r"D:\Self\05_Temp")
FRAMES_DIR = TEMP_DIR / "showcase_frames"
MP4_PATH = TEMP_DIR / "dashboard-showcase.mp4"
GIF_PATH = SHOWCASE_DIR / "dashboard-showcase.gif"
CONTACT_SHEET_PATH = TEMP_DIR / "gif_contact_sheet.png"

BASE_URL = "http://127.0.0.1:3210"
FPS = 15
DURATION_SEC = 12.6
TOTAL_FRAMES = int(round(FPS * DURATION_SEC))  # 189 frames (> 150)

PLAYWRIGHT_FFMPEG = Path(
    r"C:\Users\workb\AppData\Local\ms-playwright\ffmpeg-1013\ffmpeg-win64.exe"
)
FULL_FFMPEG_CANDIDATES = [
    Path(r"C:\Program Files\File Converter\ffmpeg.exe"),
]

SCREENSHOT_SPECS = [
    ("nav-overview", SHOWCASE_DIR / "01-overview-telemetry.png"),
    ("nav-optimizer", SHOWCASE_DIR / "02-walk-forward-optimizer.png"),
    ("nav-ledger", SHOWCASE_DIR / "03-pnl-ledger-oco.png"),
    ("nav-risk", SHOWCASE_DIR / "04-risk-ccxt-exchanges.png"),
]


def resolve_ffmpeg() -> Path:
    """Resolve an FFmpeg binary capable of H.264 MP4 + two-pass palette GIF."""
    for candidate in FULL_FFMPEG_CANDIDATES:
        if candidate.is_file():
            return candidate
    which_ffmpeg = shutil.which("ffmpeg")
    if which_ffmpeg:
        return Path(which_ffmpeg)
    if PLAYWRIGHT_FFMPEG.is_file():
        return PLAYWRIGHT_FFMPEG
    raise FileNotFoundError("No usable ffmpeg executable found.")


def is_server_ready(url: str = BASE_URL) -> bool:
    """Return True when the local Next.js server responds with HTTP 200."""
    try:
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            return 200 <= resp.status < 400
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def start_next_server() -> subprocess.Popen[bytes] | None:
    """Start the built Next.js server on port 3210 if not already listening."""
    if is_server_ready(BASE_URL):
        print(f"[server] Reusing existing Next.js server at {BASE_URL}")
        return None

    next_build_dir = WEB_DIR / ".next"
    if not next_build_dir.exists():
        raise RuntimeError(
            f"Built Next.js output not found at {next_build_dir}. Run `npm run build` in web/ first."
        )

    next_bin = WEB_DIR / "node_modules" / "next" / "dist" / "bin" / "next"
    node_cmd = shutil.which("node") or "node"
    creation_flags = (
        subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    )
    proc = subprocess.Popen(
        [node_cmd, str(next_bin), "start", "-H", "127.0.0.1", "-p", "3210"],
        cwd=str(WEB_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creation_flags,
    )

    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(
                f"Next.js server exited prematurely with code {proc.returncode}"
            )
        if is_server_ready(BASE_URL):
            print(f"[server] Next.js server listening at {BASE_URL} (pid={proc.pid})")
            return proc
        time.sleep(0.35)

    stop_next_server(proc)
    raise TimeoutError(f"Timed out waiting for Next.js server at {BASE_URL}")


def stop_next_server(proc: subprocess.Popen[bytes] | None) -> None:
    """Stop the spawned Next.js process tree cleanly on Windows or POSIX."""
    if proc is None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                check=False,
            )
        else:
            proc.terminate()
            proc.wait(timeout=5)
    finally:
        print(f"[server] Stopped Next.js server (pid={proc.pid})")


def wait_for_dashboard_hydrated(page: Page) -> None:
    """Wait for Next.js hydration, Google fonts, and initial demo fallback."""
    page.wait_for_load_state("networkidle")
    page.evaluate("() => document.fonts.ready")
    page.wait_for_selector('[data-testid="nav-overview"]', state="visible")
    # Allow loadDashboardBundle() 1500ms timeout + Recharts initial animation to finish.
    page.wait_for_timeout(1700)


def capture_static_screenshots(page: Page) -> None:
    """Capture the 4 canonical 1440x900 Zinc dashboard PNG screenshots."""
    SHOWCASE_DIR.mkdir(parents=True, exist_ok=True)
    page.goto(BASE_URL, wait_until="domcontentloaded")
    wait_for_dashboard_hydrated(page)

    for test_id, out_path in SCREENSHOT_SPECS:
        page.click(f'[data-testid="{test_id}"]')
        page.wait_for_timeout(1200)
        page.screenshot(path=str(out_path), full_page=False)
        print(f"[shot] Saved {out_path.name} ({out_path.stat().st_size:,} bytes)")


HYPERFRAMES_OVERLAY_JS = r"""
() => {
  const existing = document.getElementById("hf-promo-root");
  if (existing) existing.remove();

  const root = document.createElement("div");
  root.id = "hf-promo-root";
  Object.assign(root.style, {
    position: "fixed",
    inset: "0",
    pointerEvents: "none",
    zIndex: "9999",
    fontFamily: "var(--font-plus-jakarta), ui-sans-serif, system-ui, sans-serif",
  });

  // Scene 1: Full-canvas Zinc architectural hook card
  const hookWrap = document.createElement("div");
  hookWrap.id = "hf-hook-wrap";
  Object.assign(hookWrap.style, {
    position: "absolute",
    inset: "0",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    background:
      "radial-gradient(circle at 50% 38%, rgba(39, 39, 42, 0.34) 0%, rgba(9, 9, 11, 0.98) 68%), #09090b",
  });

  // Subtle architectural grid background
  const gridBg = document.createElement("div");
  Object.assign(gridBg.style, {
    position: "absolute",
    inset: "0",
    backgroundImage:
      "linear-gradient(to right, rgba(63, 63, 70, 0.14) 1px, transparent 1px), linear-gradient(to bottom, rgba(63, 63, 70, 0.14) 1px, transparent 1px)",
    backgroundSize: "48px 48px",
    maskImage: "radial-gradient(ellipse at center, black 35%, transparent 80%)",
    WebkitMaskImage: "radial-gradient(ellipse at center, black 35%, transparent 80%)",
  });
  hookWrap.appendChild(gridBg);

  const hookCard = document.createElement("div");
  hookCard.id = "hf-hook-card";
  Object.assign(hookCard.style, {
    position: "relative",
    width: "820px",
    padding: "42px 46px 36px",
    borderRadius: "14px",
    border: "1px solid #27272a",
    background: "rgba(17, 17, 19, 0.94)",
    boxShadow: "0 28px 80px rgba(0, 0, 0, 0.65), inset 0 1px 0 rgba(255, 255, 255, 0.05)",
    color: "#fafafa",
  });

  const eyebrow = document.createElement("div");
  eyebrow.id = "hf-hook-eyebrow";
  Object.assign(eyebrow.style, {
    display: "inline-flex",
    alignItems: "center",
    gap: "8px",
    padding: "5px 11px",
    borderRadius: "9999px",
    border: "1px solid #27272a",
    background: "#18181b",
    color: "#a1a1aa",
    fontFamily: "var(--font-jetbrains-mono), ui-monospace, monospace",
    fontSize: "11px",
    fontWeight: "500",
    letterSpacing: "0.08em",
    textTransform: "uppercase",
    marginBottom: "18px",
  });
  eyebrow.innerHTML =
    '<span style="width:7px;height:7px;border-radius:9999px;background:#10b981;display:inline-block;"></span>SPOT v2.4 · CONTROL PLANE';
  hookCard.appendChild(eyebrow);

  const title = document.createElement("h1");
  title.id = "hf-hook-title";
  Object.assign(title.style, {
    margin: "0",
    fontSize: "44px",
    lineHeight: "1.12",
    fontWeight: "700",
    letterSpacing: "-0.03em",
    color: "#fafafa",
  });
  title.textContent = "Binance Trading Bot";
  hookCard.appendChild(title);

  const subtitle = document.createElement("p");
  subtitle.id = "hf-hook-subtitle";
  Object.assign(subtitle.style, {
    margin: "10px 0 0 0",
    fontSize: "20px",
    lineHeight: "1.4",
    fontWeight: "500",
    letterSpacing: "-0.015em",
    color: "#a1a1aa",
  });
  subtitle.textContent = "Institutional Spot & AI Control Plane";
  hookCard.appendChild(subtitle);

  const badgeRow = document.createElement("div");
  Object.assign(badgeRow.style, {
    display: "grid",
    gridTemplateColumns: "repeat(2, minmax(0, 1fr))",
    gap: "10px",
    marginTop: "26px",
  });

  const badgesData = [
    ["01", "Golden-Five MTF Signals"],
    ["02", "Gemini 3.8 Structured AI"],
    ["03", "Walk-Forward Optimizer"],
    ["04", "Spot OCO & 5% Breaker"],
  ];

  const badgeEls = badgesData.map(([code, label]) => {
    const el = document.createElement("div");
    Object.assign(el.style, {
      display: "flex",
      alignItems: "center",
      gap: "10px",
      padding: "10px 14px",
      borderRadius: "8px",
      border: "1px solid #27272a",
      background: "#09090b",
      fontSize: "13px",
      fontWeight: "500",
      color: "#e4e4e7",
    });
    el.innerHTML = `<span style="font-family:var(--font-jetbrains-mono),monospace;font-size:11px;color:#10b981;font-weight:600;">${code}</span><span>${label}</span>`;
    badgeRow.appendChild(el);
    return el;
  });
  hookCard.appendChild(badgeRow);

  const progressTrack = document.createElement("div");
  Object.assign(progressTrack.style, {
    marginTop: "26px",
    height: "2px",
    width: "100%",
    background: "#27272a",
    borderRadius: "9999px",
    overflow: "hidden",
  });
  const progressFill = document.createElement("div");
  Object.assign(progressFill.style, {
    height: "100%",
    width: "0%",
    background: "linear-gradient(90deg, #10b981 0%, #fafafa 100%)",
  });
  progressTrack.appendChild(progressFill);
  hookCard.appendChild(progressTrack);

  hookWrap.appendChild(hookCard);
  root.appendChild(hookWrap);

  // Scenes 2-4: Sleek Lower-Third Narrative Caption Pill
  const lowerThird = document.createElement("div");
  lowerThird.id = "hf-lower-third";
  Object.assign(lowerThird.style, {
    position: "absolute",
    left: "calc(50% + 120px)",
    bottom: "20px",
    transform: "translateX(-50%)",
    display: "flex",
    alignItems: "center",
    gap: "12px",
    maxWidth: "820px",
    padding: "10px 16px",
    borderRadius: "10px",
    border: "1px solid rgba(63, 63, 70, 0.9)",
    background: "rgba(9, 9, 11, 0.90)",
    backdropFilter: "blur(12px)",
    WebkitBackdropFilter: "blur(12px)",
    boxShadow: "0 14px 38px rgba(0, 0, 0, 0.45)",
    color: "#fafafa",
    opacity: "0",
  });

  const ltStep = document.createElement("span");
  Object.assign(ltStep.style, {
    display: "inline-flex",
    alignItems: "center",
    justifyContent: "center",
    padding: "3px 8px",
    borderRadius: "6px",
    background: "rgba(16, 185, 129, 0.16)",
    border: "1px solid rgba(16, 185, 129, 0.35)",
    color: "#34d399",
    fontFamily: "var(--font-jetbrains-mono), monospace",
    fontSize: "11px",
    fontWeight: "600",
    letterSpacing: "0.04em",
    flexShrink: "0",
  });

  const ltText = document.createElement("span");
  Object.assign(ltText.style, {
    fontSize: "13.5px",
    fontWeight: "600",
    letterSpacing: "-0.01em",
    color: "#fafafa",
    whiteSpace: "nowrap",
  });

  const ltStatus = document.createElement("span");
  Object.assign(ltStatus.style, {
    marginLeft: "4px",
    padding: "3px 8px",
    borderRadius: "9999px",
    border: "1px solid #27272a",
    background: "#18181b",
    color: "#a1a1aa",
    fontFamily: "var(--font-jetbrains-mono), monospace",
    fontSize: "10.5px",
    fontWeight: "500",
    letterSpacing: "0.05em",
    textTransform: "uppercase",
    whiteSpace: "nowrap",
    flexShrink: "0",
  });

  lowerThird.appendChild(ltStep);
  lowerThird.appendChild(ltText);
  lowerThird.appendChild(ltStatus);
  root.appendChild(lowerThird);

  document.body.appendChild(root);

  const clamp01 = (v) => Math.max(0, Math.min(1, v));
  const easeOutCubic = (x) => 1 - Math.pow(1 - clamp01(x), 3);
  const easeInOutCubic = (x) => {
    const t = clamp01(x);
    return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  };

  window.__seek = (t) => {
    // Scene 1: Hook Card (0.0s -> 2.6s)
    if (t <= 2.65) {
      hookWrap.style.display = "flex";
      const fadeOut = t < 2.15 ? 0 : easeInOutCubic((t - 2.15) / 0.45);
      hookWrap.style.opacity = String(1 - fadeOut);

      const cardScale = 1 + 0.025 * fadeOut;
      hookCard.style.transform = `scale(${cardScale.toFixed(4)})`;

      // Frame 0 already shows card + eyebrow + title smoothly (never blank)
      const pEyebrow = easeOutCubic((t + 0.08) / 0.30);
      eyebrow.style.opacity = String(0.55 + 0.45 * pEyebrow);
      eyebrow.style.transform = `translateY(${((1 - pEyebrow) * 8).toFixed(2)}px)`;

      const pTitle = easeOutCubic((t + 0.06) / 0.38);
      title.style.opacity = String(0.65 + 0.35 * pTitle);
      title.style.transform = `translateY(${((1 - pTitle) * 10).toFixed(2)}px)`;

      const pSub = easeOutCubic((t - 0.12) / 0.40);
      subtitle.style.opacity = String(pSub);
      subtitle.style.transform = `translateY(${((1 - pSub) * 10).toFixed(2)}px)`;

      badgeEls.forEach((el, idx) => {
        const start = 0.36 + idx * 0.14;
        const p = easeOutCubic((t - start) / 0.34);
        el.style.opacity = String(p);
        el.style.transform = `translateY(${((1 - p) * 10).toFixed(2)}px)`;
      });

      const prog = clamp01(t / 2.20);
      progressFill.style.width = `${(prog * 100).toFixed(2)}%`;
    } else {
      hookWrap.style.display = "none";
    }

    // Scenes 2-4: Lower-Third Narrative Caption (2.5s -> 12.6s)
    if (t < 2.45) {
      lowerThird.style.opacity = "0";
      return;
    }

    const enterP = easeOutCubic((t - 2.45) / 0.35);
    let stepCode = "01";
    let caption = "Real-Time Kline Telemetry & Gemini 3.8 Structured Signal";
    let status = "LIVE TELEMETRY";
    let textOpacity = 1;

    if (t < 6.2) {
      stepCode = "01";
      caption = "Real-Time Kline Telemetry & Gemini 3.8 Structured Signal";
      if (t >= 5.5) {
        status = "ZINC DARK THEME";
      } else if (t >= 4.6) {
        status = "ZINC LIGHT THEME";
      } else if (t >= 3.4) {
        status = "TICK SIMULATED";
      } else {
        status = "LIVE TELEMETRY";
      }
      if (t > 6.0) {
        textOpacity = 1 - clamp01((t - 6.0) / 0.20);
      }
    } else if (t < 9.4) {
      stepCode = "02";
      caption = "Rolling In-Sample vs Out-of-Sample Walk-Forward Sweep";
      status = "WALK-FORWARD LAB";
      if (t < 6.42) {
        textOpacity = easeOutCubic((t - 6.2) / 0.22);
      } else if (t > 9.2) {
        textOpacity = 1 - clamp01((t - 9.2) / 0.20);
      }
    } else {
      stepCode = "03";
      caption = "Spot OCO Trailing BIPS · 5% Drawdown Breaker · 5 CCXT Venues";
      status = t < 11.0 ? "EXECUTION & OCO" : "RISK & CCXT";
      if (t < 9.62) {
        textOpacity = easeOutCubic((t - 9.4) / 0.22);
      }
    }

    ltStep.textContent = stepCode;
    ltText.textContent = caption;
    ltStatus.textContent = status;
    ltText.style.opacity = String(textOpacity.toFixed(3));
    ltStep.style.opacity = String(textOpacity.toFixed(3));
    ltStatus.style.opacity = String(textOpacity.toFixed(3));

    lowerThird.style.opacity = String(enterP.toFixed(3));
    lowerThird.style.transform = `translateX(-50%) translateY(${((1 - enterP) * 14).toFixed(2)}px)`;
  };

  window.__seek(0);
}
"""


def capture_promo_frames(page: Page) -> int:
    """Capture 1280x720 @ 15 fps frames with seekable DOM + live UI actions."""
    if FRAMES_DIR.exists():
        shutil.rmtree(FRAMES_DIR)
    FRAMES_DIR.mkdir(parents=True, exist_ok=True)

    page.set_viewport_size({"width": 1280, "height": 720})
    page.goto(BASE_URL, wait_until="domcontentloaded")
    wait_for_dashboard_hydrated(page)
    page.evaluate(HYPERFRAMES_OVERLAY_JS)

    # Scheduled live UI events keyed by narrative timestamp
    events = [
        (3.40, '[data-testid="btn-simulate-tick"]', "Simulate Tick #1"),
        (4.00, '[data-testid="btn-simulate-tick"]', "Simulate Tick #2"),
        (4.60, '[data-testid="btn-theme-toggle"]', "Theme -> Light"),
        (5.50, '[data-testid="btn-theme-toggle"]', "Theme -> Dark"),
        (6.20, '[data-testid="nav-optimizer"]', "Tab -> Walk-Forward Lab"),
        (9.40, '[data-testid="nav-ledger"]', "Tab -> Execution & Ledger"),
        (11.00, '[data-testid="nav-risk"]', "Tab -> Risk & Exchanges"),
    ]
    fired = [False] * len(events)
    frame_interval = 1.0 / FPS

    for idx in range(TOTAL_FRAMES):
        t = idx / FPS
        t_start = time.monotonic()

        for ev_idx, (ev_time, selector, desc) in enumerate(events):
            if not fired[ev_idx] and t >= ev_time:
                page.click(selector)
                fired[ev_idx] = True
                print(f"[promo] t={t:5.2f}s frame={idx:03d} -> {desc}")

        page.evaluate("(ts) => window.__seek(ts)", t)
        frame_path = FRAMES_DIR / f"frame_{idx:04d}.png"
        page.screenshot(path=str(frame_path), full_page=False)

        # Keep wall-clock pacing >= 1/15s after Scene 2 starts so NumberFlow &
        # Recharts animations progress smoothly alongside deterministic __seek(t).
        if t >= 2.5:
            elapsed = time.monotonic() - t_start
            if elapsed < frame_interval:
                time.sleep(frame_interval - elapsed)

    print(f"[promo] Captured {TOTAL_FRAMES} frames in {FRAMES_DIR}")
    return TOTAL_FRAMES


def encode_mp4_and_gif(ffmpeg_bin: Path) -> None:
    """Encode frames to MP4 at 15 fps, then convert to GIF via 2-pass Lanczos palette."""
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    SHOWCASE_DIR.mkdir(parents=True, exist_ok=True)

    mp4_cmd = [
        str(ffmpeg_bin),
        "-y",
        "-framerate",
        str(FPS),
        "-i",
        str(FRAMES_DIR / "frame_%04d.png"),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "18",
        "-preset",
        "slow",
        "-movflags",
        "+faststart",
        str(MP4_PATH),
    ]
    subprocess.run(mp4_cmd, check=True)
    print(f"[ffmpeg] Encoded MP4: {MP4_PATH} ({MP4_PATH.stat().st_size:,} bytes)")

    gif_filter = (
        f"fps={FPS},scale=1280:-1:flags=lanczos,"
        "split[s0][s1];"
        "[s0]palettegen=max_colors=256:stats_mode=diff[p];"
        "[s1][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle"
    )
    gif_cmd = [
        str(ffmpeg_bin),
        "-y",
        "-i",
        str(MP4_PATH),
        "-vf",
        gif_filter,
        "-loop",
        "0",
        str(GIF_PATH),
    ]
    subprocess.run(gif_cmd, check=True)
    print(f"[ffmpeg] Encoded GIF: {GIF_PATH} ({GIF_PATH.stat().st_size:,} bytes)")


def verify_and_build_contact_sheet() -> tuple[int, int]:
    """Verify GIF frame count/size and build a 6-tile 3x2 contact sheet."""
    with Image.open(GIF_PATH) as gif:
        frame_count = getattr(gif, "n_frames", 1)
        size_bytes = GIF_PATH.stat().st_size

        # Pick 6 representative frames across all 4 scenes + theme toggle
        sample_indices = [
            min(8, frame_count - 1),     # Scene 1 hook card
            min(35, frame_count - 1),    # Scene 1->2 dissolve
            min(72, frame_count - 1),    # Scene 2 Light theme + NumberFlow
            min(108, frame_count - 1),   # Scene 3 Walk-Forward Lab
            min(148, frame_count - 1),   # Scene 4 Execution & Ledger
            min(178, frame_count - 1),   # Scene 4 Risk & CCXT
        ]

        tile_w, tile_h = 640, 360
        cols, rows = 3, 2
        pad = 16
        header_h = 28
        sheet_w = cols * tile_w + (cols + 1) * pad
        sheet_h = rows * (tile_h + header_h) + (rows + 1) * pad

        sheet = Image.new("RGB", (sheet_w, sheet_h), (9, 9, 11))
        draw = ImageDraw.Draw(sheet)
        font = ImageFont.load_default()

        for slot, frame_idx in enumerate(sample_indices):
            gif.seek(frame_idx)
            tile = gif.convert("RGB").resize((tile_w, tile_h), Image.Resampling.LANCZOS)
            col = slot % cols
            row = slot // cols
            x = pad + col * (tile_w + pad)
            y = pad + row * (tile_h + header_h + pad)

            draw.text(
                (x, y + 4),
                f"frame {frame_idx:03d} ({frame_idx / FPS:.2f}s)",
                fill=(161, 161, 170),
                font=font,
            )
            sheet.paste(tile, (x, y + header_h))
            draw.rectangle(
                [x, y + header_h, x + tile_w - 1, y + header_h + tile_h - 1],
                outline=(39, 39, 42),
                width=1,
            )

        sheet.save(CONTACT_SHEET_PATH)

    print(
        f"[verify] GIF frames={frame_count}, size={size_bytes:,} bytes "
        f"({size_bytes / (1024 * 1024):.2f} MB)"
    )
    print(f"[verify] Saved 6-tile contact sheet: {CONTACT_SHEET_PATH}")

    if frame_count <= 150:
        raise AssertionError(f"Expected > 150 GIF frames, got {frame_count}")
    if size_bytes >= 8 * 1024 * 1024:
        raise AssertionError(f"Expected GIF < 8 MB, got {size_bytes} bytes")
    return frame_count, size_bytes


def main() -> int:
    ffmpeg_bin = resolve_ffmpeg()
    print(f"[init] Using FFmpeg: {ffmpeg_bin}")

    server_proc = start_next_server()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                # 1. Capture 4 static 1440x900 PNGs
                static_ctx = browser.new_context(
                    viewport={"width": 1440, "height": 900},
                    device_scale_factor=1,
                )
                static_page = static_ctx.new_page()
                capture_static_screenshots(static_page)
                static_ctx.close()

                # 2. Capture 4-scene narrative promo frames at 1280x720
                promo_ctx = browser.new_context(
                    viewport={"width": 1280, "height": 720},
                    device_scale_factor=1,
                )
                promo_page = promo_ctx.new_page()
                capture_promo_frames(promo_page)
                promo_ctx.close()
            finally:
                browser.close()
    finally:
        stop_next_server(server_proc)

    encode_mp4_and_gif(ffmpeg_bin)
    verify_and_build_contact_sheet()
    return 0


if __name__ == "__main__":
    sys.exit(main())
