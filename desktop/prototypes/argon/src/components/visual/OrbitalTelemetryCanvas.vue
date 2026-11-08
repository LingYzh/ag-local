<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import { useTheme } from '../../composables/useTheme';

const props = defineProps({
    serviceState: {
        type: String,
        default: 'STOPPED',
    },
    clientState: {
        type: String,
        default: 'idle',
    },
    listeners: {
        type: Array,
        default: () => [],
    },
    frameless: {
        type: Boolean,
        default: false,
    },
    focusX: {
        type: Number,
        default: 0.5,
    },
    focusY: {
        type: Number,
        default: 0.5,
    },
});

const { themeMode, reducedMotion } = useTheme();
const canvasRef = ref(null);
const containerRef = ref(null);

let rafId = 0;
let resizeObserver = null;
let width = 360;
let height = 260;
let dpr = 1;
let angleBase = 0.42;
let lastTs = 0;

// Spring-damped physics targets for orbital dilation & cursor gravity
const pointer = { x: 0.5, y: 0.5, active: false, sx: 0.5, sy: 0.5 };
const energy = { current: 0.4, target: 0.4 };

const particles = Array.from({ length: 48 }, (_, idx) => ({
    orbit: 0.34 + (idx % 5) * 0.19,
    phase: (idx / 48) * Math.PI * 2,
    speed: (0.22 + (idx % 6) * 0.09) * (idx % 2 === 0 ? 1 : -0.65),
    size: 1.0 + (idx % 3) * 0.6,
}));

const statusCaption = computed(() => {
    if (props.serviceState === 'READY' && props.clientState === 'running') {
        return 'PHASE LOCK // SERVING & CLIENT ACTIVE';
    }
    if (props.serviceState === 'READY') {
        return 'PHASE LOCK // LOOPBACK READY (127.0.0.1)';
    }
    if (props.serviceState === 'PREFLIGHT') {
        return 'CALIBRATING // PREFLIGHT SEQUENCE';
    }
    if (props.serviceState === 'DRAINING') {
        return 'DRAINING // FLUSHING STATE';
    }
    if (props.serviceState === 'FAILED') {
        return 'FAULT // RECOVERY REQUIRED';
    }
    if (props.serviceState === 'EXTERNAL') {
        return 'EXTERNAL // READ-ONLY TELEMETRY';
    }
    return 'STANDBY // DORMANT EQUILIBRIUM';
});

function readPalette() {
    const styles = getComputedStyle(document.documentElement);
    return {
        ring: styles.getPropertyValue('--ag-canvas-ring').trim() || 'rgba(243,239,230,0.16)',
        ringStrong: styles.getPropertyValue('--ag-canvas-ring-strong').trim() || '#4DE2FF',
        particle: styles.getPropertyValue('--ag-canvas-particle').trim() || 'rgba(243,239,230,0.5)',
        flare: styles.getPropertyValue('--ag-canvas-flare').trim() || '#FF5538',
        beam: styles.getPropertyValue('--ag-canvas-beam').trim() || '#4DE2FF',
        ok: styles.getPropertyValue('--ag-canvas-ok').trim() || '#42E3A8',
        muted: styles.getPropertyValue('--ag-ink-muted').trim() || '#8B92A0',
        faint: styles.getPropertyValue('--ag-ink-faint').trim() || '#6D7484',
    };
}

function targetEnergy() {
    if (props.serviceState === 'READY') {
        return props.clientState === 'running' ? 1.0 : 0.84;
    }
    if (props.serviceState === 'PREFLIGHT') {
        return 0.7;
    }
    if (props.serviceState === 'DRAINING') {
        return 0.48;
    }
    if (props.serviceState === 'FAILED') {
        return 0.56;
    }
    return 0.28;
}

function drawFrame(dt) {
    const canvas = canvasRef.value;
    if (!canvas) {
        return;
    }
    const ctx = canvas.getContext('2d');
    if (!ctx) {
        return;
    }

    const pal = readPalette();
    energy.target = targetEnergy();
    energy.current += (energy.target - energy.current) * Math.min(1, dt * 5);

    const pLerp = Math.min(1, dt * 7);
    pointer.sx += (pointer.x - pointer.sx) * pLerp;
    pointer.sy += (pointer.y - pointer.sy) * pLerp;

    const speedMult = props.serviceState === 'PREFLIGHT'
        ? 2.2
        : props.serviceState === 'READY'
            ? 1.0
            : props.serviceState === 'FAILED'
                ? 0.4
                : 0.22;

    if (!reducedMotion.value) {
        angleBase += dt * 0.42 * speedMult;
    }

    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, width, height);

    const effFocusX = width <= 860 && props.frameless ? 0.5 : props.focusX;
    const effFocusY = width <= 860 && props.frameless ? 0.62 : props.focusY;
    const cx = width * effFocusX + (pointer.sx - 0.5) * (props.frameless ? 22 : 12);
    const cy = height * effFocusY + (pointer.sy - 0.5) * (props.frameless ? 14 : 9);
    const maxR = props.frameless
        ? Math.min(width * 0.42, height * 0.48)
        : Math.min(width, height) * 0.41;

    // Ambient volumetric halo behind astrolabe focal center (zero rectangle bounds)
    const glow = ctx.createRadialGradient(cx, cy, maxR * 0.08, cx, cy, maxR * 1.45);
    const glowHex = props.serviceState === 'FAILED'
        ? pal.flare
        : props.serviceState === 'READY'
            ? pal.ok
            : pal.beam;
    glow.addColorStop(0, themeMode.value === 'dark' ? 'rgba(77, 226, 255, 0.11)' : 'rgba(20, 68, 196, 0.07)');
    glow.addColorStop(0.55, 'rgba(0, 0, 0, 0)');
    glow.addColorStop(1, 'rgba(0, 0, 0, 0)');
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(cx, cy, maxR * 1.45, 0, Math.PI * 2);
    ctx.fill();

    // Sweeping meridian axis hairlines extending asymmetrically across canvas
    ctx.strokeStyle = pal.ring;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, cy);
    ctx.lineTo(width, cy);
    ctx.moveTo(cx, 0);
    ctx.lineTo(cx, height);
    ctx.stroke();

    // Large sweeping horizon compass arc in frameless stage
    if (props.frameless) {
        ctx.save();
        ctx.strokeStyle = pal.ring;
        ctx.setLineDash([4, 10]);
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.arc(cx, cy, maxR * 1.38, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();
    }

    // Perimeter angular calibration ticks & cardinal degree notations
    const tickCount = 48;
    for (let i = 0; i < tickCount; i += 1) {
        const a = (i / tickCount) * Math.PI * 2 + angleBase * 0.09;
        const major = i % 4 === 0;
        const inner = major ? maxR * 0.93 : maxR * 0.985;
        const outer = maxR * 1.05;
        ctx.strokeStyle = i % 12 === 0 ? pal.ringStrong : pal.ring;
        ctx.lineWidth = i % 12 === 0 ? 1.4 : 0.85;
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(a) * inner, cy + Math.sin(a) * inner);
        ctx.lineTo(cx + Math.cos(a) * outer, cy + Math.sin(a) * outer);
        ctx.stroke();
    }

    // Concentric resonant & elliptical chronometric rings
    const ringScales = [0.38, 0.66, 0.96, 1.16];
    ringScales.forEach((scale, idx) => {
        if (idx === 3 && !props.frameless) {
            return;
        }
        const r = maxR * scale * (0.94 + energy.current * 0.08);
        ctx.save();
        ctx.strokeStyle = idx === 1 && props.serviceState === 'READY'
            ? pal.ringStrong
            : props.serviceState === 'FAILED' && idx === 0
                ? pal.flare
                : pal.ring;
        ctx.lineWidth = idx === 1 ? 1.45 : 0.95;
        if (idx === 1) {
            ctx.setLineDash([14, 7, 3, 7]);
            ctx.lineDashOffset = -angleBase * 24;
        } else if (idx === 3) {
            ctx.setLineDash([2, 8]);
        }
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();
    });

    // Rotated elliptical inclination orbit for dimensionality
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(-0.34 + angleBase * 0.06);
    ctx.strokeStyle = props.serviceState === 'READY' ? pal.ringStrong : pal.ring;
    ctx.lineWidth = 1;
    ctx.globalAlpha = 0.6;
    ctx.beginPath();
    ctx.ellipse(0, 0, maxR * 1.06, maxR * 0.42, 0, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();

    // Sweeping scanner vernier arc during active lifecycle or transitions
    ctx.save();
    ctx.strokeStyle = props.serviceState === 'FAILED'
        ? pal.flare
        : props.serviceState === 'PREFLIGHT'
            ? pal.beam
            : props.serviceState === 'READY'
                ? pal.ok
                : pal.muted;
    ctx.lineWidth = props.serviceState === 'PREFLIGHT' || props.serviceState === 'DRAINING' ? 2.5 : 1.75;
    ctx.beginPath();
    ctx.arc(cx, cy, maxR * 0.72, angleBase * 1.6, angleBase * 1.6 + Math.PI * 0.46);
    ctx.stroke();
    ctx.restore();

    // Orbital constellation particles with pointer gravity field
    const px = pointer.sx * width;
    const py = pointer.sy * height;
    particles.forEach((pt) => {
        const a = pt.phase + angleBase * pt.speed;
        let x = cx + Math.cos(a) * maxR * pt.orbit;
        let y = cy + Math.sin(a) * maxR * pt.orbit;
        if (pointer.active && !reducedMotion.value) {
            const dx = x - px;
            const dy = y - py;
            const dist = Math.hypot(dx, dy);
            if (dist > 1 && dist < 110) {
                const push = ((110 - dist) / 110) * 14;
                x += (dx / dist) * push;
                y += (dy / dist) * push;
            }
        }
        ctx.fillStyle = props.serviceState === 'FAILED' ? pal.flare : pal.particle;
        ctx.beginPath();
        ctx.arc(x, y, pt.size, 0, Math.PI * 2);
        ctx.fill();
    });

    // Loopback endpoint satellite constellation with technical labels
    const nodes = props.listeners.length
        ? props.listeners
        : [
            { capability: 'sdk', port: 19100, ready: false },
            { capability: 'gateway', port: 19101, ready: false },
            { capability: 'authentication', port: 19102, ready: false },
            { capability: 'battle_udp', port: 19104, ready: false },
        ];

    const shortTag = { sdk: 'SDK', gateway: 'GW', authentication: 'AUTH', battle_udp: 'UDP' };

    nodes.forEach((node, idx) => {
        const theta = (idx / nodes.length) * Math.PI * 2 - Math.PI * 0.32 + angleBase * 0.2;
        const radius = maxR * 0.72;
        const nx = cx + Math.cos(theta) * radius;
        const ny = cy + Math.sin(theta) * radius;

        ctx.strokeStyle = node.ready ? pal.ok : pal.ring;
        ctx.lineWidth = node.ready ? 1.5 : 0.9;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.lineTo(nx, ny);
        ctx.stroke();

        ctx.fillStyle = node.ready ? pal.ok : pal.muted;
        ctx.beginPath();
        ctx.arc(nx, ny, node.ready ? 4.5 : 3.2, 0, Math.PI * 2);
        ctx.fill();

        if (node.ready) {
            ctx.strokeStyle = pal.ok;
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.arc(nx, ny, 9.5, 0, Math.PI * 2);
            ctx.stroke();
        }

        if (props.frameless && width >= 620) {
            ctx.fillStyle = node.ready ? pal.ok : pal.faint;
            ctx.font = '600 10px "Cascadia Code", Consolas, monospace';
            const label = `${shortTag[node.capability] || 'EP'} :${node.port}`;
            ctx.fillText(label, nx + 13, ny + 3);
        }
    });

    // Core nucleus & Client interlock ring
    const coreColor = glowHex;
    ctx.fillStyle = coreColor;
    ctx.beginPath();
    ctx.arc(cx, cy, 8, 0, Math.PI * 2);
    ctx.fill();

    ctx.strokeStyle = coreColor;
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.arc(cx, cy, 16, 0, Math.PI * 2);
    ctx.stroke();

    if (props.clientState === 'running' || props.clientState === 'credentials') {
        ctx.strokeStyle = pal.flare;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(cx, cy, 24, angleBase, angleBase + Math.PI * 1.45);
        ctx.stroke();
    }

    ctx.restore();
}

function loop(ts) {
    if (!lastTs) {
        lastTs = ts;
    }
    const dt = Math.min(0.05, Math.max(0.004, (ts - lastTs) / 1000));
    lastTs = ts;
    drawFrame(dt);
    if (!reducedMotion.value) {
        rafId = requestAnimationFrame(loop);
    } else {
        rafId = 0;
    }
}

function syncSize() {
    const el = containerRef.value;
    const canvas = canvasRef.value;
    if (!el || !canvas) {
        return;
    }
    const rect = el.getBoundingClientRect();
    width = Math.max(220, Math.floor(rect.width));
    height = Math.max(200, Math.floor(rect.height));
    dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(height * dpr);
    drawFrame(0.016);
}

function setPointerNormalized(nx, ny, active = true) {
    pointer.x = Math.min(1, Math.max(0, nx));
    pointer.y = Math.min(1, Math.max(0, ny));
    pointer.active = active;
}

function clearPointer() {
    pointer.x = 0.5;
    pointer.y = 0.5;
    pointer.active = false;
}

function handlePointerMove(event) {
    const el = containerRef.value;
    if (!el) {
        return;
    }
    const rect = el.getBoundingClientRect();
    if (!rect.width || !rect.height) {
        return;
    }
    setPointerNormalized((event.clientX - rect.left) / rect.width, (event.clientY - rect.top) / rect.height, true);
}

defineExpose({ setPointerNormalized, clearPointer });

onMounted(() => {
    syncSize();
    resizeObserver = new ResizeObserver(() => {
        syncSize();
    });
    if (containerRef.value) {
        resizeObserver.observe(containerRef.value);
    }
    if (!reducedMotion.value) {
        rafId = requestAnimationFrame(loop);
    }
});

onUnmounted(() => {
    if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = 0;
    }
    if (resizeObserver) {
        resizeObserver.disconnect();
        resizeObserver = null;
    }
});

watch(
    [() => props.serviceState, () => props.clientState, () => props.listeners, () => props.focusX, themeMode, reducedMotion],
    () => {
        drawFrame(0.016);
        if (!reducedMotion.value && !rafId) {
            lastTs = 0;
            rafId = requestAnimationFrame(loop);
        }
        if (reducedMotion.value && rafId) {
            cancelAnimationFrame(rafId);
            rafId = 0;
        }
    },
);
</script>

<template>
    <div
        ref="containerRef"
        class="ag-orbital"
        :class="{ 'ag-orbital--frameless': props.frameless }"
        @pointermove="handlePointerMove"
        @pointerleave="clearPointer"
    >
        <canvas
            ref="canvasRef"
            class="ag-orbital__canvas"
            role="img"
            :aria-label="`本机服务与回环端点实时拓扑画布：${statusCaption}`"
        />
        <div v-if="!props.frameless" class="ag-orbital__overlay" aria-hidden="true">
            <span class="ag-orbital__caption ag-mono">{{ statusCaption }}</span>
            <span class="ag-orbital__coords ag-mono">LOOPBACK 127.0.0.1</span>
        </div>
    </div>
</template>

<style scoped>
.ag-orbital {
    position: relative;
    width: 100%;
    height: 100%;
    min-height: 210px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-recessed);
    overflow: hidden;
}

.ag-orbital--frameless {
    border: 0;
    border-radius: 0;
    background: transparent;
}

.ag-orbital__canvas {
    display: block;
    width: 100%;
    height: 100%;
}

.ag-orbital__overlay {
    position: absolute;
    inset-inline: 12px;
    bottom: 10px;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 6px;
    pointer-events: none;
}

.ag-orbital__caption,
.ag-orbital__coords {
    padding: 2px 7px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-xs);
    background: var(--ag-bg-glass);
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.08em;
}
</style>