<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useArgonTheme } from './theme'

export interface OrbitalListenerInput {
    id?: string
    capability?: string
    label?: string
    address?: string
    port?: number | string
    ready: boolean
}

type CanonicalServiceState = 'STOPPED' | 'PREFLIGHT' | 'READY' | 'DRAINING' | 'FAILED' | 'EXTERNAL'

interface Props {
    serviceState?: string
    clientState?: string
    listeners?: OrbitalListenerInput[]
    frameless?: boolean
    focusX?: number
    focusY?: number
}

const props = withDefaults(defineProps<Props>(), {
    serviceState: 'STOPPED',
    clientState: 'idle',
    listeners: () => [],
    frameless: false,
    focusX: 0.5,
    focusY: 0.5,
})

const { themeMode, reducedMotion } = useArgonTheme()
const canvasRef = ref<HTMLCanvasElement | null>(null)
const containerRef = ref<HTMLElement | null>(null)

let rafId = 0
let resizeObserver: ResizeObserver | null = null
let width = 360
let height = 260
let dpr = 1
let angleBase = 0.42
let lastTs = 0

const pointer = { x: 0.5, y: 0.5, active: false, sx: 0.5, sy: 0.5 }
const energy = { current: 0.4, target: 0.4 }

const particles = Array.from({ length: 48 }, (_, idx) => ({
    orbit: 0.34 + (idx % 5) * 0.19,
    phase: (idx / 48) * Math.PI * 2,
    speed: (0.22 + (idx % 6) * 0.09) * (idx % 2 === 0 ? 1 : -0.65),
    size: 1.0 + (idx % 3) * 0.6,
}))

const normalizedServiceState = computed<CanonicalServiceState>(() => {
    const raw = (props.serviceState || 'STOPPED').trim().toUpperCase()
    if (raw === 'RUNNING' || raw === 'READY') return 'READY'
    if (raw === 'CHECKING' || raw === 'STARTING' || raw === 'PREFLIGHT') return 'PREFLIGHT'
    if (raw === 'STOPPING' || raw === 'DRAINING') return 'DRAINING'
    if (raw === 'FAILED') return 'FAILED'
    if (raw === 'EXTERNAL') return 'EXTERNAL'
    return 'STOPPED'
})

const statusCaption = computed(() => {
    const state = normalizedServiceState.value
    if (state === 'READY' && props.clientState === 'running') {
        return 'PHASE LOCK // SERVING & CLIENT ACTIVE'
    }
    if (state === 'READY') {
        return 'PHASE LOCK // LOOPBACK READY (127.0.0.1)'
    }
    if (state === 'PREFLIGHT') {
        return 'CALIBRATING // PREFLIGHT SEQUENCE'
    }
    if (state === 'DRAINING') {
        return 'DRAINING // FLUSHING STATE'
    }
    if (state === 'FAILED') {
        return 'FAULT // RECOVERY REQUIRED'
    }
    if (state === 'EXTERNAL') {
        return 'EXTERNAL // READ-ONLY TELEMETRY'
    }
    return 'STANDBY // DORMANT EQUILIBRIUM'
})

function extractTag(node: OrbitalListenerInput): string {
    const key = (node.capability || node.id || '').toLowerCase()
    if (key.includes('sdk')) return 'SDK'
    if (key.includes('gate') || key === 'gw') return 'GW'
    if (key.includes('auth')) return 'AUTH'
    if (key.includes('udp') || key.includes('battle') || key.includes('game')) return 'UDP'
    return (key || 'EP').slice(0, 4).toUpperCase()
}

function extractPort(node: OrbitalListenerInput): string {
    if (node.port !== undefined && node.port !== null && String(node.port).trim() !== '') {
        return String(node.port)
    }
    if (node.address) {
        const match = node.address.match(/:(\d+)$/)
        if (match) return match[1]
    }
    return '—'
}

function readPalette() {
    const isDark = themeMode.value === 'dark'
    const fallback = isDark
        ? {
            ring: 'rgba(243,239,230,0.14)',
            ringStrong: 'rgba(77,226,255,0.45)',
            particle: 'rgba(243,239,230,0.54)',
            flare: '#FF5538',
            beam: '#4DE2FF',
            ok: '#42E3A8',
            muted: '#939AA8',
            faint: '#6D7484',
        }
        : {
            ring: 'rgba(17,19,24,0.14)',
            ringStrong: 'rgba(20,68,196,0.42)',
            particle: 'rgba(17,19,24,0.48)',
            flare: '#C72C14',
            beam: '#1444C4',
            ok: '#0F6A49',
            muted: '#5C626E',
            faint: '#767C88',
        }

    if (typeof document === 'undefined') {
        return fallback
    }
    const el = containerRef.value ?? document.documentElement
    const styles = getComputedStyle(el)
    return {
        ring: styles.getPropertyValue('--ag-canvas-ring').trim() || fallback.ring,
        ringStrong: styles.getPropertyValue('--ag-canvas-ring-strong').trim() || fallback.ringStrong,
        particle: styles.getPropertyValue('--ag-canvas-particle').trim() || fallback.particle,
        flare: styles.getPropertyValue('--ag-canvas-flare').trim() || fallback.flare,
        beam: styles.getPropertyValue('--ag-canvas-beam').trim() || fallback.beam,
        ok: styles.getPropertyValue('--ag-canvas-ok').trim() || fallback.ok,
        muted: styles.getPropertyValue('--ag-ink-muted').trim() || fallback.muted,
        faint: styles.getPropertyValue('--ag-ink-faint').trim() || fallback.faint,
    }
}

function targetEnergy(): number {
    const state = normalizedServiceState.value
    if (state === 'READY') {
        return props.clientState === 'running' ? 1.0 : 0.84
    }
    if (state === 'PREFLIGHT') return 0.7
    if (state === 'DRAINING') return 0.48
    if (state === 'FAILED') return 0.56
    return 0.28
}

function drawFrame(dt: number) {
    const canvas = canvasRef.value
    if (!canvas) {
        return
    }
    const ctx = canvas.getContext('2d')
    if (!ctx) {
        return
    }

    const pal = readPalette()
    const state = normalizedServiceState.value
    energy.target = targetEnergy()
    energy.current += (energy.target - energy.current) * Math.min(1, dt * 5)

    const pLerp = Math.min(1, dt * 7)
    pointer.sx += (pointer.x - pointer.sx) * pLerp
    pointer.sy += (pointer.y - pointer.sy) * pLerp

    const speedMult = state === 'PREFLIGHT'
        ? 2.2
        : state === 'READY'
            ? 1.0
            : state === 'FAILED'
                ? 0.4
                : 0.22

    if (!reducedMotion.value) {
        angleBase += dt * 0.42 * speedMult
    }

    ctx.save()
    ctx.scale(dpr, dpr)
    ctx.clearRect(0, 0, width, height)

    const effFocusX = width <= 860 && props.frameless ? 0.5 : props.focusX
    const effFocusY = width <= 860 && props.frameless ? 0.62 : props.focusY
    const cx = width * effFocusX + (pointer.sx - 0.5) * (props.frameless ? 22 : 12)
    const cy = height * effFocusY + (pointer.sy - 0.5) * (props.frameless ? 14 : 9)
    const maxR = props.frameless
        ? Math.min(width * 0.42, height * 0.48)
        : Math.min(width, height) * 0.41

    // Volumetric center halo (pure radial gradient without card box)
    const glow = ctx.createRadialGradient(cx, cy, maxR * 0.08, cx, cy, maxR * 1.45)
    const glowHex = state === 'FAILED'
        ? pal.flare
        : state === 'READY'
            ? pal.ok
            : pal.beam
    glow.addColorStop(0, themeMode.value === 'dark' ? 'rgba(77, 226, 255, 0.11)' : 'rgba(20, 68, 196, 0.07)')
    glow.addColorStop(0.55, 'rgba(0, 0, 0, 0)')
    glow.addColorStop(1, 'rgba(0, 0, 0, 0)')
    ctx.fillStyle = glow
    ctx.beginPath()
    ctx.arc(cx, cy, maxR * 1.45, 0, Math.PI * 2)
    ctx.fill()

    // Sweeping meridian axis hairlines across canvas
    ctx.strokeStyle = pal.ring
    ctx.lineWidth = 1
    ctx.beginPath()
    ctx.moveTo(0, cy)
    ctx.lineTo(width, cy)
    ctx.moveTo(cx, 0)
    ctx.lineTo(cx, height)
    ctx.stroke()

    if (props.frameless) {
        ctx.save()
        ctx.strokeStyle = pal.ring
        ctx.setLineDash([4, 10])
        ctx.lineWidth = 1
        ctx.beginPath()
        ctx.arc(cx, cy, maxR * 1.38, 0, Math.PI * 2)
        ctx.stroke()
        ctx.restore()
    }

    // Perimeter angular calibration ticks
    const tickCount = 48
    for (let i = 0; i < tickCount; i += 1) {
        const a = (i / tickCount) * Math.PI * 2 + angleBase * 0.09
        const major = i % 4 === 0
        const inner = major ? maxR * 0.93 : maxR * 0.985
        const outer = maxR * 1.05
        ctx.strokeStyle = i % 12 === 0 ? pal.ringStrong : pal.ring
        ctx.lineWidth = i % 12 === 0 ? 1.4 : 0.85
        ctx.beginPath()
        ctx.moveTo(cx + Math.cos(a) * inner, cy + Math.sin(a) * inner)
        ctx.lineTo(cx + Math.cos(a) * outer, cy + Math.sin(a) * outer)
        ctx.stroke()
    }

    // Concentric resonant chronometric rings
    const ringScales = [0.38, 0.66, 0.96, 1.16]
    ringScales.forEach((scale, idx) => {
        if (idx === 3 && !props.frameless) {
            return
        }
        const r = maxR * scale * (0.94 + energy.current * 0.08)
        ctx.save()
        ctx.strokeStyle = idx === 1 && state === 'READY'
            ? pal.ringStrong
            : state === 'FAILED' && idx === 0
                ? pal.flare
                : pal.ring
        ctx.lineWidth = idx === 1 ? 1.45 : 0.95
        if (idx === 1) {
            ctx.setLineDash([14, 7, 3, 7])
            ctx.lineDashOffset = -angleBase * 24
        } else if (idx === 3) {
            ctx.setLineDash([2, 8])
        }
        ctx.beginPath()
        ctx.arc(cx, cy, r, 0, Math.PI * 2)
        ctx.stroke()
        ctx.restore()
    })

    // Rotated elliptical inclination orbit
    ctx.save()
    ctx.translate(cx, cy)
    ctx.rotate(-0.34 + angleBase * 0.06)
    ctx.strokeStyle = state === 'READY' ? pal.ringStrong : pal.ring
    ctx.lineWidth = 1
    ctx.globalAlpha = 0.6
    ctx.beginPath()
    ctx.ellipse(0, 0, maxR * 1.06, maxR * 0.42, 0, 0, Math.PI * 2)
    ctx.stroke()
    ctx.restore()

    // Sweeping scanner vernier arc
    ctx.save()
    ctx.strokeStyle = state === 'FAILED'
        ? pal.flare
        : state === 'PREFLIGHT'
            ? pal.beam
            : state === 'READY'
                ? pal.ok
                : pal.muted
    ctx.lineWidth = state === 'PREFLIGHT' || state === 'DRAINING' ? 2.5 : 1.75
    ctx.beginPath()
    ctx.arc(cx, cy, maxR * 0.72, angleBase * 1.6, angleBase * 1.6 + Math.PI * 0.46)
    ctx.stroke()
    ctx.restore()

    // Orbital constellation particles with pointer repulsion field
    const px = pointer.sx * width
    const py = pointer.sy * height
    particles.forEach((pt) => {
        const a = pt.phase + angleBase * pt.speed
        let x = cx + Math.cos(a) * maxR * pt.orbit
        let y = cy + Math.sin(a) * maxR * pt.orbit
        if (pointer.active && !reducedMotion.value) {
            const dx = x - px
            const dy = y - py
            const dist = Math.hypot(dx, dy)
            if (dist > 1 && dist < 110) {
                const push = ((110 - dist) / 110) * 14
                x += (dx / dist) * push
                y += (dy / dist) * push
            }
        }
        ctx.fillStyle = state === 'FAILED' ? pal.flare : pal.particle
        ctx.beginPath()
        ctx.arc(x, y, pt.size, 0, Math.PI * 2)
        ctx.fill()
    })

    // Loopback endpoint satellite constellation
    const nodes: OrbitalListenerInput[] = props.listeners.length
        ? props.listeners
        : [
            { capability: 'sdk', port: 19100, ready: false },
            { capability: 'gateway', port: 19101, ready: false },
            { capability: 'authentication', port: 19102, ready: false },
            { capability: 'battle_udp', port: 19104, ready: false },
        ]

    nodes.forEach((node, idx) => {
        const theta = (idx / nodes.length) * Math.PI * 2 - Math.PI * 0.32 + angleBase * 0.2
        const radius = maxR * 0.72
        const nx = cx + Math.cos(theta) * radius
        const ny = cy + Math.sin(theta) * radius

        ctx.strokeStyle = node.ready ? pal.ok : pal.ring
        ctx.lineWidth = node.ready ? 1.5 : 0.9
        ctx.beginPath()
        ctx.moveTo(cx, cy)
        ctx.lineTo(nx, ny)
        ctx.stroke()

        ctx.fillStyle = node.ready ? pal.ok : pal.muted
        ctx.beginPath()
        ctx.arc(nx, ny, node.ready ? 4.5 : 3.2, 0, Math.PI * 2)
        ctx.fill()

        if (node.ready) {
            ctx.strokeStyle = pal.ok
            ctx.lineWidth = 1
            ctx.beginPath()
            ctx.arc(nx, ny, 9.5, 0, Math.PI * 2)
            ctx.stroke()
        }

        if (props.frameless && width >= 620) {
            ctx.fillStyle = node.ready ? pal.ok : pal.faint
            ctx.font = '600 10px "Cascadia Code", Consolas, monospace'
            const label = `${extractTag(node)} :${extractPort(node)}`
            ctx.fillText(label, nx + 13, ny + 3)
        }
    })

    // Core nucleus & Client interlock ring
    ctx.fillStyle = glowHex
    ctx.beginPath()
    ctx.arc(cx, cy, 8, 0, Math.PI * 2)
    ctx.fill()

    ctx.strokeStyle = glowHex
    ctx.lineWidth = 1.4
    ctx.beginPath()
    ctx.arc(cx, cy, 16, 0, Math.PI * 2)
    ctx.stroke()

    if (props.clientState === 'running' || props.clientState === 'credentials') {
        ctx.strokeStyle = pal.flare
        ctx.lineWidth = 2
        ctx.beginPath()
        ctx.arc(cx, cy, 24, angleBase, angleBase + Math.PI * 1.45)
        ctx.stroke()
    }

    ctx.restore()
}

function loop(ts: number) {
    if (!lastTs) {
        lastTs = ts
    }
    const dt = Math.min(0.05, Math.max(0.004, (ts - lastTs) / 1000))
    lastTs = ts
    drawFrame(dt)
    if (!reducedMotion.value && typeof requestAnimationFrame === 'function') {
        rafId = requestAnimationFrame(loop)
    } else {
        rafId = 0
    }
}

function syncSize() {
    const el = containerRef.value
    const canvas = canvasRef.value
    if (!el || !canvas) {
        return
    }
    const rect = el.getBoundingClientRect()
    width = Math.max(220, Math.floor(rect.width))
    height = Math.max(200, Math.floor(rect.height))
    dpr = Math.min(2, window.devicePixelRatio || 1)
    canvas.width = Math.floor(width * dpr)
    canvas.height = Math.floor(height * dpr)
    drawFrame(0.016)
}

function setPointerNormalized(nx: number, ny: number, active = true) {
    pointer.x = Math.min(1, Math.max(0, nx))
    pointer.y = Math.min(1, Math.max(0, ny))
    pointer.active = active
}

function clearPointer() {
    pointer.x = 0.5
    pointer.y = 0.5
    pointer.active = false
}

function handlePointerMove(event: PointerEvent) {
    const el = containerRef.value
    if (!el) {
        return
    }
    const rect = el.getBoundingClientRect()
    if (!rect.width || !rect.height) {
        return
    }
    setPointerNormalized((event.clientX - rect.left) / rect.width, (event.clientY - rect.top) / rect.height, true)
}

defineExpose({ setPointerNormalized, clearPointer })

onMounted(() => {
    syncSize()
    if (typeof ResizeObserver !== 'undefined') {
        resizeObserver = new ResizeObserver(() => {
            syncSize()
        })
        if (containerRef.value) {
            resizeObserver.observe(containerRef.value)
        }
    }
    if (!reducedMotion.value && typeof requestAnimationFrame === 'function') {
        rafId = requestAnimationFrame(loop)
    }
})

onUnmounted(() => {
    if (rafId && typeof cancelAnimationFrame === 'function') {
        cancelAnimationFrame(rafId)
        rafId = 0
    }
    if (resizeObserver) {
        resizeObserver.disconnect()
        resizeObserver = null
    }
})

watch(
    [() => props.serviceState, () => props.clientState, () => props.listeners, () => props.focusX, () => props.focusY, themeMode, reducedMotion],
    () => {
        drawFrame(0.016)
        if (!reducedMotion.value && !rafId && typeof requestAnimationFrame === 'function') {
            lastTs = 0
            rafId = requestAnimationFrame(loop)
        }
        if (reducedMotion.value && rafId && typeof cancelAnimationFrame === 'function') {
            cancelAnimationFrame(rafId)
            rafId = 0
        }
    },
    { deep: true },
)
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
