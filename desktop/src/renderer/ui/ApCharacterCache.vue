<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import type { CharacterCacheStatus } from '../../shared/character-models';
import ApButton from './ApButton.vue';
import ApViewerDialog from './ApViewerDialog.vue';

const props = defineProps<{ initial: CharacterCacheStatus }>();
const emit = defineEmits<{ lock: [value: boolean] }>();
const cache = ref<CharacterCacheStatus>(props.initial);
const error = ref('');
const pending = ref(false);
const confirmation = ref<'start' | 'clear'>();
const working = computed(() => cache.value?.phase === 'running' || cache.value?.phase === 'pausing');
const label = computed(() => {
    switch (cache.value?.phase) {
        case 'running': return pending.value ? '正在暂停…' : '暂停预缓存';
        case 'pausing': return '正在暂停…';
        case 'paused': return '继续预缓存';
        case 'error': return '重试未完成项';
        case 'complete': return '全部外观已缓存';
        default: return cache.value?.ready ? '继续预缓存' : '预缓存全部外观';
    }
});
let timer: number | undefined;
let sequence = 0;

async function refresh(action: 'getCharacterCache' | 'startCharacterCache' | 'pauseCharacterCache' | 'clearCharacterCache' = 'getCharacterCache') {
    window.clearTimeout(timer);
    const version = ++sequence;
    pending.value = action !== 'getCharacterCache';
    try {
        const result = await window.apDesktop![action]();
        if (version !== sequence) return;
        if (!result.ok) throw new Error(result.error.detail);
        cache.value = result.value;
        emit('lock', working.value);
        error.value = '';
    } catch (cause) {
        if (version === sequence) error.value = cause instanceof Error ? cause.message : '读取预缓存状态失败。';
    } finally {
        if (version === sequence) {
            pending.value = false;
            schedule();
        }
    }
}

function schedule() {
    window.clearTimeout(timer);
    if (!document.hidden) timer = window.setTimeout(() => void refresh(), working.value ? 850 : 2500);
}
function onFocus() { if (!document.hidden && !pending.value) void refresh(); }
function confirm() {
    const action = confirmation.value;
    confirmation.value = undefined;
    if (action) void refresh(action === 'clear' ? 'clearCharacterCache' : 'startCharacterCache');
}
onMounted(() => {
    window.addEventListener('focus', onFocus);
    document.addEventListener('visibilitychange', onFocus);
    schedule();
});
onBeforeUnmount(() => {
    sequence++;
    window.clearTimeout(timer);
    window.removeEventListener('focus', onFocus);
    document.removeEventListener('visibilitychange', onFocus);
});
</script>

<template>
    <div class="character-cache" aria-label="角色预缓存">
        <h3 v-if="working">{{ cache.phase === 'pausing' || pending ? '正在完成当前外观' : '正在预缓存角色外观' }}</h3>
        <ApButton variant="secondary" :disabled="pending || cache?.phase === 'complete' || cache?.phase === 'pausing'"
            @click="working ? refresh('pauseCharacterCache') : confirmation = 'start'">{{ label }}</ApButton>
        <template v-if="cache && (cache.ready || working || cache.phase === 'error' || cache.phase === 'paused')">
            <progress :value="cache.ready" :max="cache.total || 1" aria-label="角色预缓存进度"></progress>
            <span>已缓存 {{ cache.ready }} / {{ cache.total }}<template v-if="cache.ready < cache.total"> · 剩余 {{ cache.total - cache.ready }}</template></span>
            <span v-if="cache.failed">{{ cache.failed }} 个外观未能提取</span>
        </template>
        <span v-if="working && cache.currentKey">当前外观 {{ cache.currentKey }}</span>
        <span v-if="error || cache?.detail" role="status">{{ error || cache?.detail }}</span>
        <details v-if="cache?.directory">
            <summary>缓存位置</summary>
            <code>{{ cache.directory }}</code>
        </details>
        <ApButton v-if="!working && cache.directory" variant="ghost" size="sm"
            :disabled="pending" @click="confirmation = 'clear'">清除预缓存</ApButton>
        <ApViewerDialog v-if="confirmation" :title="confirmation === 'clear' ? '清除预缓存' : '预缓存全部外观'"
            @cancel="confirmation = undefined">
            <span v-if="confirmation === 'clear'">清除当前客户端版本的模型预缓存。已另存的导出文件会保留。</span>
            <span v-else>共 {{ cache.total }} 个外观，已缓存 {{ cache.ready }} 个。将一并缓存配套武器和可切换形态。提取期间将暂停浏览和导出，可随时暂停并续跑。</span>
            <code>{{ cache.directory }}</code>
            <template #actions>
                <ApButton variant="secondary" @click="confirmation = undefined">取消</ApButton>
                <ApButton :variant="confirmation === 'clear' ? 'danger' : 'primary'" @click="confirm">
                    {{ confirmation === 'clear' ? '确认清除' : '开始预缓存' }}
                </ApButton>
            </template>
        </ApViewerDialog>
    </div>
</template>

<style scoped>
.character-cache { display: grid; gap: 4px; min-width: 0; font-size: .78rem; color: var(--ag-ink-muted); }
.character-cache h3 { margin: 0 0 8px; color: var(--ag-ink-primary); font: 600 1.35rem var(--ag-font-editorial); }
progress { width: 100%; height: 6px; accent-color: var(--ag-accent); }
summary { width: fit-content; cursor: pointer; }
code { display: block; margin-top: 4px; font-size: .74rem; overflow-wrap: anywhere; user-select: text; }
</style>
