/**
 * RepoDNA — Interactive 3D Architectural Code Helix (Canvas 2D, Final Polish)
 *
 * Purely illustrative 3D sculpture composed exclusively of monospace source code
 * glyphs and code-character base-pair rungs. Zero solid backbone curves.
 *
 * Craftsmanship & engineering guarantees:
 * - Deterministic 3D helix geometry with real perspective projection & Z-sorting.
 * - Projected 2D arc-length glyph placement using measured glyph widths (zero unintended overlap).
 * - Strong rear-strand visibility in both Graphite Copper (dark) and Mineral Paper (light).
 * - Keyboard rotation (Arrow keys), Space (pause/resume), R / Reset button (reset view).
 * - Pointer drag with touch-action: pan-y (never blocks vertical mobile scroll).
 * - Pauses rendering when offscreen (IntersectionObserver) or tab hidden (visibilitychange).
 * - Respects prefers-reduced-motion; caps DPR at 2.
 */
(function () {
  "use strict";

  const STRAND_A =
    "import { ast, graph } from 'repodna/core'; " +
    "fn parse_tree(lang: TreeSitter) -> ModuleGraph { " +
    "let scc = tarjan_scc(&edges); " +
    "export const dag = build_topology(files, zero_exec=true); } ";

  const STRAND_B =
    "def pack_context(task: str, budget: int) -> DeltaPack: " +
    "assert target_exec is False; " +
    "return mcp.read_only(tools=47, sarif='2.1.0', local_first=True) " +
    "# federate('repodna-workspace.yml', openapi='3.1') ";

  const RUNG_TOKENS = [
    "ast::9",
    "dep->dag",
    "ARCH-001",
    "cc+dup",
    "sarif2.1",
    "mcp[47]",
    "openapi",
    "0-exec",
  ];

  const MONO_FONT = 'ui-monospace, "Cascadia Code", "SFMono-Regular", Menlo, Consolas, monospace';

  function createHelix(canvas, options = {}) {
    const ctx = canvas.getContext("2d", { alpha: true });
    if (!ctx) return null;

    const pauseBtn = options.pauseBtn || null;
    const resetBtn = options.resetBtn || null;
    const tiltAngle = typeof options.tilt === "number" ? options.tilt : -0.1;
    const INITIAL_ROT_Y = typeof options.initialRotY === "number" ? options.initialRotY : 0.52;
    const INITIAL_ROT_X = typeof options.initialRotX === "number" ? options.initialRotX : 0.06;
    const reducedMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");

    let dpr = Math.min(window.devicePixelRatio || 1, 2);
    let cssW = 580;
    let cssH = 580;
    let rotY = INITIAL_ROT_Y;
    let rotX = INITIAL_ROT_X;
    let autoRotate = !reducedMotionQuery.matches;
    let userPaused = false;
    let isVisible = true;
    let isDocHidden = document.hidden;
    let rafId = null;
    let lastTime = 0;

    // Performance telemetry
    const perfStats = {
      frameCount: 0,
      frameTimesMs: [],
      glyphCount: 0,
      dpr: dpr,
      pausedOffscreen: false,
    };

    // Drag state
    let dragging = false;
    let dragStartX = 0;
    let dragStartY = 0;
    let dragBaseRotY = 0;
    let dragBaseRotX = 0;

    // Precomputed deterministic 3D curve samples
    const CURVE_SAMPLES = 320;
    const TURNS = 1.85;
    const T_MAX = TURNS * Math.PI * 2;
    let radius = 134;
    let heightSpan = 486;
    let strandCurveA = [];
    let strandCurveB = [];
    let rungSpecs = [];

    function buildCurves(isCompact) {
      radius = isCompact ? 104 : 134;
      heightSpan = isCompact ? 376 : 486;
      const yTop = -heightSpan / 2;
      strandCurveA = new Array(CURVE_SAMPLES);
      strandCurveB = new Array(CURVE_SAMPLES);

      for (let i = 0; i < CURVE_SAMPLES; i++) {
        const u = i / (CURVE_SAMPLES - 1);
        const t = u * T_MAX;
        const y = yTop + u * heightSpan;
        strandCurveA[i] = { x: Math.sin(t) * radius, y, z: -Math.cos(t) * radius };
        strandCurveB[i] = { x: Math.sin(t + Math.PI) * radius, y, z: -Math.cos(t + Math.PI) * radius };
      }

      const rungCount = isCompact ? 10 : 14;
      rungSpecs = [];
      for (let r = 0; r < rungCount; r++) {
        const u = 0.06 + (r / (rungCount - 1)) * 0.88;
        const t = u * T_MAX;
        const y = yTop + u * heightSpan;
        const token = RUNG_TOKENS[r % RUNG_TOKENS.length];
        rungSpecs.push({
          a: { x: Math.sin(t) * radius, y, z: -Math.cos(t) * radius },
          b: { x: Math.sin(t + Math.PI) * radius, y, z: -Math.cos(t + Math.PI) * radius },
          token,
          isAlert: token === "ARCH-001",
        });
      }
    }

    function isDarkActive() {
      const meta = document.querySelector('meta[name="color-scheme"]');
      const content = (meta?.getAttribute("content") || "dark light").trim();
      if (content === "dark") return true;
      if (content === "light") return false;
      return window.matchMedia("(prefers-color-scheme: dark)").matches;
    }

    function readPalette() {
      if (isDarkActive()) {
        return {
          accentA: "#E4AD80",
          accentB: "#A2BCB3",
          ink2: "#B0AEA6",
          ink3: "#8C9099",
          line: "#34373C",
          alert: "#E07A5F",
          minBackAlpha: 0.42,
        };
      }
      return {
        accentA: "#3F6154",
        accentB: "#8F5536",
        ink2: "#525753",
        ink3: "#676D68",
        line: "#CBC6BC",
        alert: "#9E4332",
        minBackAlpha: 0.44,
      };
    }

    function projectPoint(p, cx, cy, scaleFit, fov, cosY, sinY, cosX, sinX, cosT, sinT) {
      const x1 = p.x * cosY - p.z * sinY;
      const z1 = p.x * sinY + p.z * cosY;
      const y2 = p.y * cosX - z1 * sinX;
      const z2 = p.y * sinX + z1 * cosX;
      const x3 = x1 * cosT - y2 * sinT;
      const y3 = x1 * sinT + y2 * cosT;
      const persp = fov / (fov + z2 + 170);
      return {
        sx: cx + x3 * persp * scaleFit,
        sy: cy + y3 * persp * scaleFit,
        z: z2,
        persp,
      };
    }

    function resize() {
      const rect = canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      cssW = rect.width;
      cssH = rect.height;
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      perfStats.dpr = dpr;
      canvas.width = Math.round(cssW * dpr);
      canvas.height = Math.round(cssH * dpr);
      buildCurves(cssW < 420);
      renderFrame();
    }

    function renderFrame() {
      const t0 = performance.now();
      const pal = readPalette();
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, cssW, cssH);

      const cx = cssW * 0.52;
      const cy = cssH * 0.5;
      const scaleFit = Math.min(cssW / 350, cssH / 510);
      const fov = 580;

      // Subtle architectural degree ticks along left margin
      ctx.save();
      ctx.strokeStyle = pal.line;
      ctx.fillStyle = pal.ink3;
      ctx.lineWidth = 1;
      ctx.font = `10px ${MONO_FONT}`;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      const degs = ["000°", "180°", "360°", "540°"];
      for (let i = 0; i < degs.length; i++) {
        const yy = cssH * (0.12 + i * 0.25);
        ctx.globalAlpha = 0.6;
        ctx.beginPath();
        ctx.moveTo(4, yy);
        ctx.lineTo(14, yy);
        ctx.stroke();
        ctx.globalAlpha = 0.78;
        ctx.fillText(degs[i], 20, yy);
      }
      ctx.restore();

      const cosY = Math.cos(rotY);
      const sinY = Math.sin(rotY);
      const cosX = Math.cos(rotX);
      const sinX = Math.sin(rotX);
      const cosT = Math.cos(tiltAngle);
      const sinT = Math.sin(tiltAngle);

      const drawList = [];
      const baseFont = Math.max(12.2, 16.4 * scaleFit);

      // Helper: project a strand curve & place glyphs strictly by measured projected arc length
      function sampleStrand(curve, stream, color, isStrandA) {
        const proj = new Array(curve.length);
        const cumS = new Array(curve.length);
        cumS[0] = 0;

        for (let i = 0; i < curve.length; i++) {
          proj[i] = projectPoint(curve[i], cx, cy, scaleFit, fov, cosY, sinY, cosX, sinX, cosT, sinT);
          if (i > 0) {
            cumS[i] = cumS[i - 1] + Math.hypot(proj[i].sx - proj[i - 1].sx, proj[i].sy - proj[i - 1].sy);
          }
        }

        let charIdx = 0;
        let lastPlacedS = -999;
        let lastHalfW = 0;

        for (let i = 0; i < curve.length; i++) {
          const pt = proj[i];
          const depthNorm = Math.max(0, Math.min(1, (-pt.z + radius) / (radius * 2)));
          const fontSize = Math.max(9.8, baseFont * pt.persp * (0.76 + 0.44 * depthNorm));
          const weight = depthNorm > 0.52 ? "600" : "500";
          const ch = stream[charIdx % stream.length];

          ctx.font = `${weight} ${fontSize.toFixed(1)}px ${MONO_FONT}`;
          const measuredW = ch === " " ? fontSize * 0.42 : ctx.measureText(ch).width;
          const curHalfW = measuredW * 0.5;
          const adaptivePad = 1.6 + 1.4 * depthNorm;

          if (cumS[i] - lastPlacedS < lastHalfW + curHalfW + adaptivePad) {
            continue;
          }

          // Compute projected tangent for subtle ribbon alignment
          const iPrev = Math.max(0, i - 2);
          const iNext = Math.min(curve.length - 1, i + 2);
          const dx = proj[iNext].sx - proj[iPrev].sx;
          const dy = proj[iNext].sy - proj[iPrev].sy;
          let angle = Math.atan2(dy, dx);
          if (angle > Math.PI / 2) angle -= Math.PI;
          else if (angle < -Math.PI / 2) angle += Math.PI;
          const tilt = angle * 0.48;

          const alpha = pal.minBackAlpha + (0.98 - pal.minBackAlpha) * Math.pow(depthNorm, 1.15);

          if (ch !== " ") {
            drawList.push({
              z: pt.z,
              sx: pt.sx,
              sy: pt.sy,
              tilt,
              ch,
              font: `${weight} ${fontSize.toFixed(1)}px ${MONO_FONT}`,
              color,
              alpha,
            });

            // Subtle tubular twin rail dot/bracket on strong foreground spans (never collides with primary glyph)
            if (depthNorm > 0.62 && charIdx % 4 === 0) {
              const len = Math.hypot(dx, dy) || 1;
              const nx = (-dy / len) * (isStrandA ? 11.5 : -11.5) * scaleFit;
              const ny = (dx / len) * (isStrandA ? 11.5 : -11.5) * scaleFit;
              drawList.push({
                z: pt.z + 6,
                sx: pt.sx + nx,
                sy: pt.sy + ny,
                tilt: 0,
                ch: isStrandA ? "·" : ":",
                font: `400 ${(fontSize * 0.72).toFixed(1)}px ${MONO_FONT}`,
                color: pal.ink3,
                alpha: alpha * 0.55,
              });
            }
          }

          lastPlacedS = cumS[i];
          lastHalfW = curHalfW;
          charIdx += 1;
        }
      }

      sampleStrand(strandCurveA, STRAND_A, pal.accentA, true);
      sampleStrand(strandCurveB, STRAND_B, pal.accentB, false);

      // Adaptive code-character base-pair rungs (only drawn when projected chord has clean clearance)
      for (let r = 0; r < rungSpecs.length; r++) {
        const rs = rungSpecs[r];
        const pA = projectPoint(rs.a, cx, cy, scaleFit, fov, cosY, sinY, cosX, sinX, cosT, sinT);
        const pB = projectPoint(rs.b, cx, cy, scaleFit, fov, cosY, sinY, cosX, sinX, cosT, sinT);
        const chord = Math.hypot(pB.sx - pA.sx, pB.sy - pA.sy);
        if (chord < 68) continue;

        // Order left-to-right in screen space so rung token always reads naturally
        const leftPt = pA.sx <= pB.sx ? pA : pB;
        const rightPt = pA.sx <= pB.sx ? pB : pA;
        const chars = rs.token.split("");
        const insetFrac = Math.min(0.24, 22 / chord);
        const usableSpan = chord * (1 - insetFrac * 2);
        const rungFontSize = Math.max(9.2, Math.min(11.4, baseFont * 0.68));
        const maxCharsFit = Math.floor(usableSpan / (rungFontSize * 0.72));
        if (maxCharsFit < chars.length) continue;

        const rungColor = rs.isAlert ? pal.alert : pal.ink2;
        const rungWeight = rs.isAlert ? "600" : "500";
        const rungFont = `${rungWeight} ${rungFontSize.toFixed(1)}px ${MONO_FONT}`;

        for (let c = 0; c < chars.length; c++) {
          const f = insetFrac + (c / Math.max(1, chars.length - 1)) * (1 - insetFrac * 2);
          const sx = leftPt.sx + (rightPt.sx - leftPt.sx) * f;
          const sy = leftPt.sy + (rightPt.sy - leftPt.sy) * f;
          const z = leftPt.z + (rightPt.z - leftPt.z) * f;
          const depthNorm = Math.max(0, Math.min(1, (-z + radius) / (radius * 2)));
          const alpha = (rs.isAlert ? 0.62 : 0.45) + 0.42 * depthNorm;

          drawList.push({
            z: z + 2,
            sx,
            sy,
            tilt: 0,
            ch: chars[c],
            font: rungFont,
            color: rungColor,
            alpha,
          });
        }
      }

      // Strict painter's algorithm Z-sort (back-to-front)
      drawList.sort((a, b) => b.z - a.z);

      ctx.textAlign = "center";
      ctx.textBaseline = "middle";

      for (let i = 0; i < drawList.length; i++) {
        const g = drawList[i];
        ctx.globalAlpha = g.alpha;
        ctx.fillStyle = g.color;
        ctx.font = g.font;
        if (g.tilt !== 0) {
          ctx.save();
          ctx.translate(g.sx, g.sy);
          ctx.rotate(g.tilt);
          ctx.fillText(g.ch, 0, 0);
          ctx.restore();
        } else {
          ctx.fillText(g.ch, g.sx, g.sy);
        }
      }

      ctx.globalAlpha = 1;
      const dt = performance.now() - t0;
      perfStats.frameCount += 1;
      perfStats.glyphCount = drawList.length;
      if (perfStats.frameTimesMs.length < 180) {
        perfStats.frameTimesMs.push(dt);
      }
    }

    function shouldAnimate() {
      return autoRotate && !userPaused && isVisible && !isDocHidden;
    }

    function tick(now) {
      if (!shouldAnimate()) {
        rafId = null;
        return;
      }
      if (!lastTime) lastTime = now;
      const dtSec = Math.min(0.05, (now - lastTime) / 1000);
      lastTime = now;
      if (!dragging) {
        rotY += dtSec * 0.26;
      }
      renderFrame();
      rafId = requestAnimationFrame(tick);
    }

    function syncLoop() {
      perfStats.pausedOffscreen = !isVisible || isDocHidden;
      if (shouldAnimate() && !rafId) {
        lastTime = 0;
        rafId = requestAnimationFrame(tick);
      } else if (!shouldAnimate() && rafId) {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
    }

    function updatePauseButton() {
      if (!pauseBtn) return;
      const running = autoRotate && !userPaused;
      pauseBtn.setAttribute("aria-pressed", String(!running));
      const label = pauseBtn.querySelector("[data-pause-label]");
      const iconPause = pauseBtn.querySelector("[data-icon-pause]");
      const iconPlay = pauseBtn.querySelector("[data-icon-play]");
      if (label) label.textContent = running ? "Pause" : "Resume";
      if (iconPause) iconPause.hidden = !running;
      if (iconPlay) iconPlay.hidden = running;
    }

    function resetView() {
      rotY = INITIAL_ROT_Y;
      rotX = INITIAL_ROT_X;
      renderFrame();
    }

    function togglePause() {
      if (autoRotate && !userPaused) {
        userPaused = true;
      } else {
        autoRotate = true;
        userPaused = false;
      }
      updatePauseButton();
      syncLoop();
    }

    // Pointer drag (touch-action: pan-y keeps vertical mobile scroll unblocked)
    canvas.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 && e.pointerType === "mouse") return;
      dragging = true;
      dragStartX = e.clientX;
      dragStartY = e.clientY;
      dragBaseRotY = rotY;
      dragBaseRotX = rotX;
      canvas.setPointerCapture?.(e.pointerId);
      canvas.classList.add("is-dragging");
    });

    canvas.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      rotY = dragBaseRotY + (e.clientX - dragStartX) * 0.0085;
      rotX = Math.max(-0.45, Math.min(0.45, dragBaseRotX + (e.clientY - dragStartY) * 0.004));
      renderFrame();
    });

    function endDrag(e) {
      if (!dragging) return;
      dragging = false;
      canvas.classList.remove("is-dragging");
      try {
        canvas.releasePointerCapture?.(e.pointerId);
      } catch {}
    }

    canvas.addEventListener("pointerup", endDrag);
    canvas.addEventListener("pointercancel", endDrag);

    // Accessible keyboard rotation & reset directly on focused canvas
    canvas.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight") {
        e.preventDefault();
        rotY += 0.24;
        renderFrame();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        rotY -= 0.24;
        renderFrame();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        rotX = Math.max(-0.45, rotX - 0.08);
        renderFrame();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        rotX = Math.min(0.45, rotX + 0.08);
        renderFrame();
      } else if (e.key === " ") {
        e.preventDefault();
        togglePause();
      } else if (e.key === "r" || e.key === "R") {
        e.preventDefault();
        resetView();
      }
    });

    if (pauseBtn) {
      pauseBtn.addEventListener("click", togglePause);
      updatePauseButton();
    }

    if (resetBtn) {
      resetBtn.addEventListener("click", resetView);
    }

    reducedMotionQuery.addEventListener("change", (e) => {
      autoRotate = !e.matches;
      userPaused = false;
      updatePauseButton();
      syncLoop();
      renderFrame();
    });

    if ("IntersectionObserver" in window) {
      const io = new IntersectionObserver(
        (entries) => {
          isVisible = entries.some((en) => en.isIntersecting);
          syncLoop();
        },
        { threshold: 0.05 }
      );
      io.observe(canvas);
    }

    document.addEventListener("visibilitychange", () => {
      isDocHidden = document.hidden;
      syncLoop();
    });

    const metaObserver = new MutationObserver(() => renderFrame());
    const metaEl = document.querySelector('meta[name="color-scheme"]');
    if (metaEl) metaObserver.observe(metaEl, { attributes: true, attributeFilter: ["content"] });

    window.addEventListener("resize", resize);
    resize();
    syncLoop();

    return {
      renderFrame,
      resetView,
      setAngle: (degY, degX = 3.5) => {
        userPaused = true;
        updatePauseButton();
        syncLoop();
        rotY = (degY * Math.PI) / 180;
        rotX = (degX * Math.PI) / 180;
        renderFrame();
      },
      getPerfStats: () => ({
        ...perfStats,
        rotY,
        rotX,
        isRunning: Boolean(rafId),
      }),
    };
  }

  window.RepoDNAHelix = { createHelix };
})();
