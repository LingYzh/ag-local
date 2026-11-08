import { onUnmounted, ref, watch } from 'vue';
import { useTheme } from './useTheme';

/**
 * Damped harmonic spring numeric follower.
 * Immediately snaps when reduced-motion is enabled.
 * @param {import('vue').Ref<number>} targetRef
 * @param {{ stiffness?: number, damping?: number, precision?: number }} [options]
 */
export function useSpringValue(targetRef, options = {}) {
    const stiffness = options.stiffness ?? 170;
    const damping = options.damping ?? 24;
    const precision = options.precision ?? 0.05;

    const { reducedMotion } = useTheme();
    const current = ref(Number.isFinite(targetRef.value) ? targetRef.value : 0);

    let velocity = 0;
    let frameId = 0;
    let lastTime = 0;

    function stop() {
        if (frameId) {
            cancelAnimationFrame(frameId);
            frameId = 0;
        }
    }

    function tick(now) {
        if (!lastTime) {
            lastTime = now;
        }
        const dt = Math.min(0.032, Math.max(0.004, (now - lastTime) / 1000));
        lastTime = now;

        const target = Number.isFinite(targetRef.value) ? targetRef.value : 0;
        const force = (target - current.value) * stiffness;
        velocity = (velocity + force * dt) * Math.exp(-damping * dt);
        current.value += velocity * dt;

        if (Math.abs(target - current.value) < precision && Math.abs(velocity) < precision) {
            current.value = target;
            velocity = 0;
            frameId = 0;
            lastTime = 0;
            return;
        }
        frameId = requestAnimationFrame(tick);
    }

    watch(
        [targetRef, reducedMotion],
        ([target, reduced]) => {
            const safeTarget = Number.isFinite(target) ? target : 0;
            if (reduced) {
                stop();
                current.value = safeTarget;
                velocity = 0;
                return;
            }
            if (!frameId) {
                lastTime = 0;
                frameId = requestAnimationFrame(tick);
            }
        },
        { immediate: true },
    );

    onUnmounted(stop);

    return current;
}

/**
 * Subtle pointer magnetic offset for kinetic buttons and plaques.
 * @param {{ strength?: number }} [options]
 */
export function useMagneticOffset(options = {}) {
    const strength = options.strength ?? 6;
    const { reducedMotion } = useTheme();
    const offsetX = ref(0);
    const offsetY = ref(0);
    const hovered = ref(false);

    function onPointerMove(event) {
        if (reducedMotion.value || event.pointerType === 'touch' || !(event.currentTarget instanceof HTMLElement)) {
            onPointerLeave();
            return;
        }
        const element = event.currentTarget;
        const rect = element.getBoundingClientRect();
        if (!rect.width || !rect.height) {
            return;
        }

        // Measure from the resting position, including during the CSS transition.
        // Reading the translated rect directly makes the pointer feed back into itself.
        const transform = getComputedStyle(element).transform;
        const matrix = transform === 'none' ? null : new DOMMatrixReadOnly(transform);
        const left = rect.left - (matrix?.m41 ?? 0);
        const top = rect.top - (matrix?.m42 ?? 0);
        const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
        const nx = clamp((event.clientX - left) / rect.width - 0.5, -0.5, 0.5);
        const ny = clamp((event.clientY - top) / rect.height - 0.5, -0.5, 0.5);

        // Honor both explicit visual boundaries and every ancestor scroll/clip port.
        // An edge-aligned button can move inward, but never outside its container.
        const bounds = { left: 0, top: 0, right: document.documentElement.clientWidth, bottom: window.innerHeight };
        for (let ancestor = element.parentElement; ancestor; ancestor = ancestor.parentElement) {
            const style = getComputedStyle(ancestor);
            const boundary = ancestor.hasAttribute('data-ag-motion-boundary');
            const clipsX = boundary || /^(auto|scroll|hidden|clip)$/.test(style.overflowX);
            const clipsY = boundary || /^(auto|scroll|hidden|clip)$/.test(style.overflowY);
            if (!clipsX && !clipsY) {
                continue;
            }
            const ancestorRect = ancestor.getBoundingClientRect();
            const clipLeft = ancestorRect.left + ancestor.clientLeft;
            const clipTop = ancestorRect.top + ancestor.clientTop;
            if (clipsX) {
                bounds.left = Math.max(bounds.left, clipLeft);
                bounds.right = Math.min(bounds.right, clipLeft + ancestor.clientWidth);
            }
            if (clipsY) {
                bounds.top = Math.max(bounds.top, clipTop);
                bounds.bottom = Math.min(bounds.bottom, clipTop + ancestor.clientHeight);
            }
        }

        offsetX.value = clamp(
            Math.round(nx * strength * 10) / 10,
            Math.min(0, bounds.left - left),
            Math.max(0, bounds.right - left - rect.width),
        );
        offsetY.value = clamp(
            Math.round(ny * strength * 10) / 10,
            Math.min(0, bounds.top - top),
            Math.max(0, bounds.bottom - top - rect.height),
        );
        hovered.value = true;
    }

    function onPointerLeave() {
        offsetX.value = 0;
        offsetY.value = 0;
        hovered.value = false;
    }

    watch(reducedMotion, (reduced) => {
        if (reduced) {
            onPointerLeave();
        }
    });

    return {
        offsetX,
        offsetY,
        hovered,
        onPointerMove,
        onPointerLeave,
    };
}
