/**
 * RepoDNA — Interactive 3D Architectural Code Helix (Canvas 2D, Temporally Stable & Atlas-Accelerated)
 *
 * Purely illustrative 3D sculpture composed exclusively of persistent monospace
 * source code glyphs and code-character base-pair rungs. Zero solid backbone curves.
 *
 * Engineering architecture:
 * - Persistent 3D object-space glyph geometry: glyphs are placed once by 3D helical
 *   arc length and never reassigned or redistributed during rotation (zero jitter/teleportation).
 * - Pre-rendered bounded OffscreenCanvas/Canvas glyph atlas: zero ctx.font or
 *   ctx.measureText calls inside the animation hot path; rebuilt only on theme/DPR change.
 * - Preallocated Float32Array/Int32Array projection & sort buffers with O(N) insertion sort
 *   on frame-coherent depth order (near-zero per-frame GC allocations).
 * - Continuous smoothstep opacity & rung fade transitions (no abrupt thresholds).
 * - Single requestAnimationFrame scheduler with coalesced pointer input, frame-rate-independent
 *   angular velocity (60Hz/120Hz/144Hz), and restrained exponential drag/reset smoothing.
 * - Full idle/accessibility support: IntersectionObserver offscreen pause, visibilitychange
 *   hidden-tab pause, prefers-reduced-motion, keyboard rotation & reset, DPR cap <= 2.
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
  const ROLE_A = 0;
  const ROLE_B = 1;
  const ROLE_RUNG = 2;
  const ROLE_ALERT = 3;

  function smoothstep(edge0, edge1, x) {
    const t = Math.max(0, Math.min(1, (x - edge0) / (edge1 - edge0)));
    return t * t * (3 - 2 * t);
  }

  function createHelix(canvas, options = {}) {
    const ctx = canvas.getContext("2d", { alpha: true });
    if (!ctx) return null;

    const pauseBtn = options.pauseBtn || null;
    const resetBtn = options.resetBtn || null;
    const tiltAngle = typeof options.tilt === "number" ? options.tilt : -0.1;
    const COS_T = Math.cos(tiltAngle);
    const SIN_T = Math.sin(tiltAngle);
    const INITIAL_ROT_Y = typeof options.initialRotY === "number" ? options.initialRotY : 0.52;
    const INITIAL_ROT_X = typeof options.initialRotX === "number" ? options.initialRotX : 0.06;
    const reducedMotionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");

    let dpr = Math.min(window.devicePixelRatio || 1, 2);
    let cssW = 580;
    let cssH = 580;
    let isCompactMode = false;

    // Rotation state (current & smoothed target — single scheduler drives all renders)
    let rotY = INITIAL_ROT_Y;
    let rotX = INITIAL_ROT_X;
    let targetRotY = INITIAL_ROT_Y;
    let targetRotX = INITIAL_ROT_X;

    let autoRotate = !reducedMotionQuery.matches;
    let userPaused = false;
    let isVisible = true;
    let isDocHidden = document.hidden;
    let needsRender = true;
    let rafId = null;
    let lastTime = 0;

    // Drag state (coalesced — pointermove never calls renderFrame directly)
    let dragging = false;
    let dragStartX = 0;
    let dragStartY = 0;
    let dragBaseRotY = 0;
    let dragBaseRotX = 0;

    // Cached theme palette & pre-rendered bounded glyph atlas
    let cachedDark = null;
    let palette = null;
    let atlasCanvas = null;
    let atlasCellPx = 44;
    let atlasFontPx = 28;
    const atlasMap = new Map(); // key: `${role}:${ch}` -> { x, y }

    // Persistent 3D object-space glyph geometry (flat TypedArrays — zero GC in render loop)
    let radius = 134;
    let heightSpan = 486;
    let glyphCount = 0;
    let rungCount = 0;

    let gx = new Float32Array(0);
    let gy = new Float32Array(0);
    let gz = new Float32Array(0);
    let tx = new Float32Array(0);
    let ty = new Float32Array(0);
    let tz = new Float32Array(0);
    let gRole = new Uint8Array(0);
    let gRungIdx = new Int16Array(0);
    let gAtlasX = new Float32Array(0);
    let gAtlasY = new Float32Array(0);
    let gCharList = [];

    // Preallocated rung endpoint coordinates
    let rAx = new Float32Array(0);
    let rAy = new Float32Array(0);
    let rAz = new Float32Array(0);
    let rBx = new Float32Array(0);
    let rBy = new Float32Array(0);
    let rBz = new Float32Array(0);
    let rungFade = new Float32Array(0);

    // Preallocated per-frame projection & depth-sort buffers
    let projX = new Float32Array(0);
    let projY = new Float32Array(0);
    let projZ = new Float32Array(0);
    let projSize = new Float32Array(0);
    let projAlpha = new Float32Array(0);
    let projTilt = new Float32Array(0);
    let sortOrder = new Int32Array(0);

    // Pre-rendered static degree ticks overlay cache
    let ticksDirty = true;
    let ticksCanvas = null;

    // Telemetry ring buffer (bounded to 180 samples)
    const FRAME_RING_CAP = 180;
    const frameTimesRing = new Float32Array(FRAME_RING_CAP);
    let frameRingCount = 0;
    let frameRingCursor = 0;
    let totalFramesRendered = 0;

    function isDarkActive() {
      const meta = document.querySelector('meta[name="color-scheme"]');
      const content = (meta?.getAttribute("content") || "dark light").trim();
      if (content === "dark") return true;
      if (content === "light") return false;
      return window.matchMedia("(prefers-color-scheme: dark)").matches;
    }

    function updatePaletteAndAtlas(force = false) {
      const dark = isDarkActive();
      if (!force && dark === cachedDark && atlasCanvas) return false;
      cachedDark = dark;

      palette = dark
        ? {
            accentA: "#E4AD80",
            accentB: "#A2BCB3",
            ink2: "#B4B2AA",
            ink3: "#9A9DA5",
            line: "#34373C",
            alert: "#E07A5F",
            minBackAlpha: 0.44,
          }
        : {
            accentA: "#3F6154",
            accentB: "#8F5536",
            ink2: "#4E534F",
            ink3: "#565C57",
            line: "#CBC6BC",
            alert: "#9E4332",
            minBackAlpha: 0.46,
          };

      const roleColors = [palette.accentA, palette.accentB, palette.ink2, palette.alert];

      // Collect bounded unique (role, char) pairs
      const entries = [];
      const seen = new Set();
      function registerStream(str, role) {
        for (let i = 0; i < str.length; i++) {
          const ch = str[i];
          if (ch === " ") continue;
          const key = `${role}:${ch}`;
          if (!seen.has(key)) {
            seen.add(key);
            entries.push({ key, role, ch });
          }
        }
      }
      registerStream(STRAND_A, ROLE_A);
      registerStream(STRAND_B, ROLE_B);
      for (let r = 0; r < RUNG_TOKENS.length; r++) {
        const tok = RUNG_TOKENS[r];
        registerStream(tok, tok === "ARCH-001" ? ROLE_ALERT : ROLE_RUNG);
      }

      atlasCellPx = Math.round(36 * dpr);
      atlasFontPx = Math.round(23 * dpr);
      const cols = 16;
      const rows = Math.ceil(entries.length / cols);
      const aw = cols * atlasCellPx;
      const ah = rows * atlasCellPx;

      atlasCanvas =
        typeof OffscreenCanvas !== "undefined"
          ? new OffscreenCanvas(aw, ah)
          : Object.assign(document.createElement("canvas"), { width: aw, height: ah });

      const actx = atlasCanvas.getContext("2d");
      actx.clearRect(0, 0, aw, ah);
      actx.textAlign = "center";
      actx.textBaseline = "middle";
      actx.font = `600 ${atlasFontPx}px ${MONO_FONT}`;

      atlasMap.clear();
      const half = atlasCellPx * 0.5;
      for (let i = 0; i < entries.length; i++) {
        const e = entries[i];
        const ax = (i % cols) * atlasCellPx;
        const ay = Math.floor(i / cols) * atlasCellPx;
        actx.fillStyle = roleColors[e.role];
        actx.fillText(e.ch, ax + half, ay + half);
        atlasMap.set(e.key, { x: ax, y: ay });
      }

      // Sync atlas coordinates onto persistent glyphs
      for (let i = 0; i < glyphCount; i++) {
        const uv = atlasMap.get(`${gRole[i]}:${gCharList[i]}`);
        if (uv) {
          gAtlasX[i] = uv.x;
          gAtlasY[i] = uv.y;
        }
      }

      ticksDirty = true;
      needsRender = true;
      return true;
    }

    function buildPersistentGeometry(compact) {
      isCompactMode = compact;
      radius = compact ? 104 : 134;
      heightSpan = compact ? 376 : 486;
      const turns = 1.85;
      const tMax = turns * Math.PI * 2;
      const yTop = -heightSpan * 0.5;
      const dyDt = heightSpan / tMax;

      // Exact 3D helical arc-length spacing (ds/dt is constant for a circular helix)
      const strandSteps = compact ? 64 : 88;
      const rCount = compact ? 10 : 14;
      rungCount = rCount;

      const tempGlyphs = [];

      function appendStrand(phase, stream, role) {
        let charCursor = 0;
        for (let i = 0; i < strandSteps; i++) {
          const ch = stream[charCursor % stream.length];
          charCursor += 1;
          if (ch === " ") continue;
          const u = i / (strandSteps - 1);
          const t = u * tMax;
          const angle = t + phase;
          const sinA = Math.sin(angle);
          const cosA = Math.cos(angle);
          const x = sinA * radius;
          const y = yTop + u * heightSpan;
          const z = -cosA * radius;
          // Unit 3D tangent along strand
          const dxdt = cosA * radius;
          const dzdt = sinA * radius;
          const tLen = Math.hypot(dxdt, dyDt, dzdt) || 1;
          tempGlyphs.push({
            x,
            y,
            z,
            tx: dxdt / tLen,
            ty: dyDt / tLen,
            tz: dzdt / tLen,
            role,
            rungIdx: -1,
            ch,
          });
        }
      }

      appendStrand(0, STRAND_A, ROLE_A);
      appendStrand(Math.PI, STRAND_B, ROLE_B);

      // Persistent 3D base-pair rungs
      rAx = new Float32Array(rCount);
      rAy = new Float32Array(rCount);
      rAz = new Float32Array(rCount);
      rBx = new Float32Array(rCount);
      rBy = new Float32Array(rCount);
      rBz = new Float32Array(rCount);
      rungFade = new Float32Array(rCount);

      for (let r = 0; r < rCount; r++) {
        const u = 0.06 + (r / (rCount - 1)) * 0.88;
        const t = u * tMax;
        const y = yTop + u * heightSpan;
        const xA = Math.sin(t) * radius;
        const zA = -Math.cos(t) * radius;
        const xB = Math.sin(t + Math.PI) * radius;
        const zB = -Math.cos(t + Math.PI) * radius;

        rAx[r] = xA;
        rAy[r] = y;
        rAz[r] = zA;
        rBx[r] = xB;
        rBy[r] = y;
        rBz[r] = zB;

        const token = RUNG_TOKENS[r % RUNG_TOKENS.length];
        const role = token === "ARCH-001" ? ROLE_ALERT : ROLE_RUNG;
        const nChars = token.length;
        for (let c = 0; c < nChars; c++) {
          const ch = token[c];
          if (ch === " ") continue;
          const f = 0.19 + (c / Math.max(1, nChars - 1)) * 0.62;
          tempGlyphs.push({
            x: xA + (xB - xA) * f,
            y,
            z: zA + (zB - zA) * f,
            tx: 0,
            ty: 0,
            tz: 0,
            role,
            rungIdx: r,
            ch,
          });
        }
      }

      glyphCount = tempGlyphs.length;
      gx = new Float32Array(glyphCount);
      gy = new Float32Array(glyphCount);
      gz = new Float32Array(glyphCount);
      tx = new Float32Array(glyphCount);
      ty = new Float32Array(glyphCount);
      tz = new Float32Array(glyphCount);
      gRole = new Uint8Array(glyphCount);
      gRungIdx = new Int16Array(glyphCount);
      gAtlasX = new Float32Array(glyphCount);
      gAtlasY = new Float32Array(glyphCount);
      gCharList = new Array(glyphCount);

      projX = new Float32Array(glyphCount);
      projY = new Float32Array(glyphCount);
      projZ = new Float32Array(glyphCount);
      projSize = new Float32Array(glyphCount);
      projAlpha = new Float32Array(glyphCount);
      projTilt = new Float32Array(glyphCount);
      sortOrder = new Int32Array(glyphCount);

      for (let i = 0; i < glyphCount; i++) {
        const g = tempGlyphs[i];
        gx[i] = g.x;
        gy[i] = g.y;
        gz[i] = g.z;
        tx[i] = g.tx;
        ty[i] = g.ty;
        tz[i] = g.tz;
        gRole[i] = g.role;
        gRungIdx[i] = g.rungIdx;
        gCharList[i] = g.ch;
        sortOrder[i] = i;

        const uv = atlasMap.get(`${g.role}:${g.ch}`);
        if (uv) {
          gAtlasX[i] = uv.x;
          gAtlasY[i] = uv.y;
        }
      }
    }

    function rebuildTicksCache() {
      const w = Math.max(1, Math.round(cssW * dpr));
      const h = Math.max(1, Math.round(cssH * dpr));
      ticksCanvas =
        typeof OffscreenCanvas !== "undefined"
          ? new OffscreenCanvas(w, h)
          : Object.assign(document.createElement("canvas"), { width: w, height: h });
      const tctx = ticksCanvas.getContext("2d");
      tctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      tctx.clearRect(0, 0, cssW, cssH);
      tctx.strokeStyle = palette.line;
      tctx.fillStyle = palette.ink3;
      tctx.lineWidth = 1;
      tctx.font = `10px ${MONO_FONT}`;
      tctx.textAlign = "left";
      tctx.textBaseline = "middle";
      const degs = ["000°", "180°", "360°", "540°"];
      for (let i = 0; i < degs.length; i++) {
        const yy = cssH * (0.12 + i * 0.25);
        tctx.globalAlpha = 0.6;
        tctx.beginPath();
        tctx.moveTo(4, yy);
        tctx.lineTo(14, yy);
        tctx.stroke();
        tctx.globalAlpha = 0.78;
        tctx.fillText(degs[i], 20, yy);
      }
      tctx.globalAlpha = 1;
      ticksDirty = false;
    }

    function resize() {
      const rect = canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      cssW = rect.width;
      cssH = rect.height;
      const nextDpr = Math.min(window.devicePixelRatio || 1, 2);
      const dprChanged = nextDpr !== dpr;
      dpr = nextDpr;
      canvas.width = Math.round(cssW * dpr);
      canvas.height = Math.round(cssH * dpr);

      const nextCompact = cssW < 420;
      if (!atlasCanvas || dprChanged) {
        updatePaletteAndAtlas(true);
      }
      if (glyphCount === 0 || nextCompact !== isCompactMode) {
        buildPersistentGeometry(nextCompact);
      }
      ticksDirty = true;
      needsRender = true;
      ensureScheduled();
    }

    function renderFrame() {
      const t0 = performance.now();
      if (!palette || !atlasCanvas) updatePaletteAndAtlas(true);
      if (ticksDirty) rebuildTicksCache();

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, cssW, cssH);
      ctx.drawImage(ticksCanvas, 0, 0, cssW, cssH);

      const cx = cssW * 0.52;
      const cy = cssH * 0.5;
      const scaleFit = Math.min(cssW / 350, cssH / 510);
      const fov = 580;
      const inv2R = 1 / (radius * 2);
      const minBack = palette.minBackAlpha;
      const alphaSpan = 0.98 - minBack;
      const baseDrawPx = Math.max(18.5, 25.5 * scaleFit);

      const cosY = Math.cos(rotY);
      const sinY = Math.sin(rotY);
      const cosX = Math.cos(rotX);
      const sinX = Math.sin(rotX);

      // 1. Compute continuous smoothstep fade for each persistent base-pair rung
      for (let r = 0; r < rungCount; r++) {
        const ax1 = rAx[r] * cosY - rAz[r] * sinY;
        const az1 = rAx[r] * sinY + rAz[r] * cosY;
        const ay2 = rAy[r] * cosX - az1 * sinX;
        const az2 = rAy[r] * sinX + az1 * cosX;
        const ax3 = ax1 * COS_T - ay2 * SIN_T;
        const ay3 = ax1 * SIN_T + ay2 * COS_T;
        const pA = fov / (fov + az2 + 170);

        const bx1 = rBx[r] * cosY - rBz[r] * sinY;
        const bz1 = rBx[r] * sinY + rBz[r] * cosY;
        const by2 = rBy[r] * cosX - bz1 * sinX;
        const bz2 = rBy[r] * sinX + bz1 * cosX;
        const bx3 = bx1 * COS_T - by2 * SIN_T;
        const by3 = bx1 * SIN_T + by2 * COS_T;
        const pB = fov / (fov + bz2 + 170);

        const dx = (bx3 * pB - ax3 * pA) * scaleFit;
        const dy = (by3 * pB - ay3 * pA) * scaleFit;
        const chord = Math.hypot(dx, dy);
        rungFade[r] = smoothstep(42, 96, chord);
      }

      // 2. Transform & project all persistent 3D glyphs (zero allocations)
      for (let i = 0; i < glyphCount; i++) {
        const x = gx[i];
        const y = gy[i];
        const z = gz[i];

        const x1 = x * cosY - z * sinY;
        const z1 = x * sinY + z * cosY;
        const y2 = y * cosX - z1 * sinX;
        const z2 = y * sinX + z1 * cosX;
        const x3 = x1 * COS_T - y2 * SIN_T;
        const y3 = x1 * SIN_T + y2 * COS_T;

        const persp = fov / (fov + z2 + 170);
        projX[i] = cx + x3 * persp * scaleFit;
        projY[i] = cy + y3 * persp * scaleFit;
        projZ[i] = z2;

        const depthNorm = Math.max(0, Math.min(1, (-z2 + radius) * inv2R));
        const depthCurve = depthNorm * depthNorm * (3 - 2 * depthNorm);
        const rIdx = gRungIdx[i];

        if (rIdx >= 0) {
          const rf = rungFade[rIdx];
          projSize[i] = baseDrawPx * persp * 0.68;
          const isAlert = gRole[i] === ROLE_ALERT;
          projAlpha[i] = rf * ((isAlert ? 0.58 : 0.42) + 0.44 * depthCurve);
          projTilt[i] = 0;
        } else {
          projSize[i] = baseDrawPx * persp * (0.76 + 0.44 * depthNorm);
          projAlpha[i] = minBack + alphaSpan * depthCurve;

          // Project tangent vector for continuous ribbon alignment
          const t1x = tx[i] * cosY - tz[i] * sinY;
          const t1z = tx[i] * sinY + tz[i] * cosY;
          const t2y = ty[i] * cosX - t1z * sinX;
          const t3x = t1x * COS_T - t2y * SIN_T;
          const t3y = t1x * SIN_T + t2y * COS_T;
          let ang = Math.atan2(t3y, t3x);
          if (ang > Math.PI * 0.5) ang -= Math.PI;
          else if (ang < -Math.PI * 0.5) ang += Math.PI;
          projTilt[i] = ang * 0.42;
        }
      }

      // 3. O(N) in-place Insertion Sort on persistent sortOrder (back-to-front: descending projZ)
      for (let i = 1; i < glyphCount; i++) {
        const key = sortOrder[i];
        const keyZ = projZ[key];
        let j = i - 1;
        while (j >= 0 && projZ[sortOrder[j]] < keyZ) {
          sortOrder[j + 1] = sortOrder[j];
          j--;
        }
        sortOrder[j + 1] = key;
      }

      // 4. Draw all glyphs from pre-rendered atlas (zero font switching / zero measureText)
      const cell = atlasCellPx;
      for (let k = 0; k < glyphCount; k++) {
        const idx = sortOrder[k];
        const alpha = projAlpha[idx];
        if (alpha < 0.02) continue;

        const size = projSize[idx];
        const half = size * 0.5;
        const sx = projX[idx];
        const sy = projY[idx];
        const tilt = projTilt[idx];

        ctx.globalAlpha = alpha;
        if (tilt !== 0) {
          ctx.save();
          ctx.translate(sx, sy);
          ctx.rotate(tilt);
          ctx.drawImage(atlasCanvas, gAtlasX[idx], gAtlasY[idx], cell, cell, -half, -half, size, size);
          ctx.restore();
        } else {
          ctx.drawImage(atlasCanvas, gAtlasX[idx], gAtlasY[idx], cell, cell, sx - half, sy - half, size, size);
        }
      }

      ctx.globalAlpha = 1;
      needsRender = false;

      const dtMs = performance.now() - t0;
      totalFramesRendered += 1;
      frameTimesRing[frameRingCursor] = dtMs;
      frameRingCursor = (frameRingCursor + 1) % FRAME_RING_CAP;
      if (frameRingCount < FRAME_RING_CAP) frameRingCount += 1;
    }

    function isSettled() {
      return Math.abs(targetRotY - rotY) < 0.0004 && Math.abs(targetRotX - rotX) < 0.0004;
    }

    function shouldKeepLoopAlive() {
      if (!isVisible || isDocHidden) return false;
      if (autoRotate && !userPaused) return true;
      if (dragging) return true;
      if (needsRender || !isSettled()) return true;
      return false;
    }

    function tick(now) {
      rafId = null;
      if (!isVisible || isDocHidden) {
        lastTime = 0;
        return;
      }

      if (!lastTime) lastTime = now;
      // Clamp dt to 50ms so returning from a hidden tab never produces a rotation jump
      const dtSec = Math.min(0.05, Math.max(0, (now - lastTime) / 1000));
      lastTime = now;

      let moved = false;
      if (autoRotate && !userPaused && !dragging) {
        const delta = dtSec * 0.26;
        targetRotY += delta;
        rotY += delta;
        moved = true;
      }

      if (!isSettled()) {
        // Frame-rate-independent exponential smoothing (60Hz / 120Hz / 144Hz consistent)
        const lerp = 1 - Math.exp(-18 * dtSec);
        rotY += (targetRotY - rotY) * lerp;
        rotX += (targetRotX - rotX) * lerp;
        if (isSettled()) {
          rotY = targetRotY;
          rotX = targetRotX;
        }
        moved = true;
      }

      if (moved || needsRender) {
        renderFrame();
      }

      if (shouldKeepLoopAlive()) {
        rafId = requestAnimationFrame(tick);
      } else {
        lastTime = 0;
      }
    }

    function ensureScheduled() {
      if (!isVisible || isDocHidden) {
        if (rafId !== null) {
          cancelAnimationFrame(rafId);
          rafId = null;
        }
        lastTime = 0;
        return;
      }
      if (shouldKeepLoopAlive() && rafId === null) {
        lastTime = 0;
        rafId = requestAnimationFrame(tick);
      }
    }

    function updatePauseButton() {
      if (!pauseBtn) return;
      const running = autoRotate && !userPaused;
      pauseBtn.setAttribute("aria-pressed", String(!running));
      const label = pauseBtn.querySelector("[data-pause-label]");
      const iconPause = pauseBtn.querySelector("[data-icon-pause]");
      const iconPlay = pauseBtn.querySelector("[data-icon-play]");
      if (label) {
        label.textContent = running
          ? (pauseBtn.dataset.labelPause || "Pause")
          : (pauseBtn.dataset.labelResume || "Resume");
      }
      if (iconPause) iconPause.hidden = !running;
      if (iconPlay) iconPlay.hidden = running;
    }

    function resetView() {
      targetRotY = INITIAL_ROT_Y;
      targetRotX = INITIAL_ROT_X;
      if (reducedMotionQuery.matches) {
        rotY = INITIAL_ROT_Y;
        rotX = INITIAL_ROT_X;
      }
      needsRender = true;
      ensureScheduled();
    }

    function togglePause() {
      if (autoRotate && !userPaused) {
        userPaused = true;
      } else {
        autoRotate = true;
        userPaused = false;
      }
      updatePauseButton();
      ensureScheduled();
    }

    // Coalesced pointer drag (NEVER calls renderFrame directly — single rAF scheduler!)
    canvas.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 && e.pointerType === "mouse") return;
      dragging = true;
      dragStartX = e.clientX;
      dragStartY = e.clientY;
      dragBaseRotY = targetRotY;
      dragBaseRotX = targetRotX;
      canvas.setPointerCapture?.(e.pointerId);
      canvas.classList.add("is-dragging");
      ensureScheduled();
    });

    canvas.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      targetRotY = dragBaseRotY + (e.clientX - dragStartX) * 0.0085;
      targetRotX = Math.max(-0.45, Math.min(0.45, dragBaseRotX + (e.clientY - dragStartY) * 0.004));
      needsRender = true;
      ensureScheduled();
    });

    function endDrag(e) {
      if (!dragging) return;
      dragging = false;
      canvas.classList.remove("is-dragging");
      try {
        canvas.releasePointerCapture?.(e.pointerId);
      } catch {}
      ensureScheduled();
    }

    canvas.addEventListener("pointerup", endDrag);
    canvas.addEventListener("pointercancel", endDrag);

    // Accessible keyboard rotation & reset
    canvas.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight") {
        e.preventDefault();
        targetRotY += 0.24;
        needsRender = true;
        ensureScheduled();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        targetRotY -= 0.24;
        needsRender = true;
        ensureScheduled();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        targetRotX = Math.max(-0.45, targetRotX - 0.08);
        needsRender = true;
        ensureScheduled();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        targetRotX = Math.min(0.45, targetRotX + 0.08);
        needsRender = true;
        ensureScheduled();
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
      needsRender = true;
      ensureScheduled();
    });

    if ("IntersectionObserver" in window) {
      const io = new IntersectionObserver(
        (entries) => {
          isVisible = entries.some((en) => en.isIntersecting);
          ensureScheduled();
        },
        { threshold: 0.05 }
      );
      io.observe(canvas);
    }

    document.addEventListener("visibilitychange", () => {
      isDocHidden = document.hidden;
      ensureScheduled();
    });

    const metaObserver = new MutationObserver(() => {
      if (updatePaletteAndAtlas(false)) {
        ensureScheduled();
      }
    });
    const metaEl = document.querySelector('meta[name="color-scheme"]');
    if (metaEl) metaObserver.observe(metaEl, { attributes: true, attributeFilter: ["content"] });

    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
      if (updatePaletteAndAtlas(false)) {
        ensureScheduled();
      }
    });

    window.addEventListener("resize", resize);
    updatePaletteAndAtlas(true);
    resize();

    return {
      renderFrame,
      resetView,
      refreshLabels: updatePauseButton,
      resetPerfStats: () => {
        frameRingCount = 0;
        frameRingCursor = 0;
      },
      setAngle: (degY, degX = 3.5) => {
        userPaused = true;
        updatePauseButton();
        rotY = (degY * Math.PI) / 180;
        rotX = (degX * Math.PI) / 180;
        targetRotY = rotY;
        targetRotX = rotX;
        needsRender = true;
        renderFrame();
        ensureScheduled();
      },
      getPerfStats: () => {
        const samples = [];
        for (let i = 0; i < frameRingCount; i++) {
          samples.push(frameTimesRing[i]);
        }
        return {
          frameCount: totalFramesRendered,
          frameTimesMs: samples,
          glyphCount,
          dpr,
          pausedOffscreen: !isVisible || isDocHidden,
          rotY,
          rotX,
          isRunning: rafId !== null,
        };
      },
    };
  }

  window.RepoDNAHelix = { createHelix };
})();
