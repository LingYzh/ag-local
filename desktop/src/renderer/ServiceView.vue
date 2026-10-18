<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { UApp } from '@lingyzh/ui';
import { ApButton, ApNotice, ApServiceConsole } from './ui';
import type { ApServiceConsoleState, ApServiceEvent } from './ui';
import { callDesktop } from './api/desktop';
import type { FoundationFault } from '../shared/contracts';
import type { LocalGameStatus } from '../shared/local-game-contracts';
import type { LocalClientStatus } from '../shared/local-client-contracts';
import FoundationView from './FoundationView.vue';

defineEmits<{ components: [] }>();
const status = ref<LocalGameStatus | null>(null);
const client = ref<LocalClientStatus | null>(null);
const clientError = ref<FoundationFault | null>(null);
const launchingClient = ref(false);
const dark = ref(false);
const busy = ref('');
const error = ref<FoundationFault | null>(null);
let disposed = false;
let polling = false;
let timer: ReturnType<typeof setInterval> | undefined;

const snapshot = computed(() => status.value?.snapshot ?? null);
const save = computed(() => status.value?.save ?? snapshot.value?.save ?? null);
const viewState = computed<ApServiceConsoleState>(() => {
    if (status.value?.state === 'READY' && status.value.serviceReady) return 'running';
    if (status.value?.state === 'DRAINING') return 'stopping';
    if (status.value?.state === 'PREFLIGHT') {
        return ['checking', 'preparing'].includes(status.value.phase ?? '') ? 'checking' : 'starting';
    }
    if (status.value?.state === 'FAILED') return 'failed';
    return 'stopped';
});
const eventLabels: Record<string, [string, string]> = {
    configured: ['本机配置已核对', '已读取当前运行配置和存档摘要。'],
    configuration_invalid: ['运行配置需要检查', '当前启动配置未通过校验，请检查环境后刷新。'],
    save_unavailable: ['存档暂时不可用', '存档摘要读取失败，请检查环境后刷新。'],
    checking: ['正在检查运行环境', '核对本机配置与已批准的启动文件。'],
    preparing: ['正在准备服务实例', '校验运行环境，并为本次服务创建独立绑定。'],
    starting: ['正在启动游戏服务', '等待服务确认身份与本机接口健康状态。'],
    binding: ['正在更新客户端绑定', '保留账号和存档，将客户端连接到本次实例。'],
    ready: ['游戏服务已就绪', '可单独点击“启动客户端”进入游戏。'],
    status: ['状态核对完成', '服务身份、健康状态与存档摘要已更新。'],
    stopping: ['正在正常停止服务', '等待当前实例完成退出并释放监听。'],
    stopped: ['服务已停止', '本地游戏进度已保留，可以再次启动服务。'],
    expired: ['本次运行时间已到', '服务已正常停止，需要继续时重新开服。'],
    failed: ['服务操作需要处理', '查看错误提示，处理后重新检查或启动。'],
};
const events = computed<ApServiceEvent[]>(() => (status.value?.events ?? []).map(event => {
    const key = event.code.replace(/^LOCAL_GAME_(?:PROGRESS_)?/, '').toLowerCase();
    const [title, detail] = eventLabels[key] ?? ['服务状态更新', '本次运行状态已更新。'];
    return { id: event.id, time: formatTime(event.at), level: event.level, title, detail };
}).reverse());
const endpoints = computed(() => (snapshot.value?.listeners ?? []).map(listener => ({
    id: listener.capability,
    label: ({ sdk: 'SDK', gateway: '网关', authentication: '游戏认证' })[listener.capability],
    address: `${listener.capability === 'sdk' ? 'http' : 'tcp'}://${listener.address}:${listener.port}`,
    ready: listener.ready && status.value?.state === 'READY',
})));
const uptime = computed(() => {
    if (status.value?.state !== 'READY' || !snapshot.value) return '—';
    const seconds = Math.max(0, Math.floor((Date.now() - Date.parse(snapshot.value.startedAt)) / 1000));
    return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
        .map(value => String(value).padStart(2, '0')).join(':');
});

function formatTime(value: string | null | undefined): string {
    if (!value || !Number.isFinite(Date.parse(value))) return '—';
    return new Date(value).toLocaleTimeString('zh-CN', { hour12: false });
}

function poll(): void {
    if (disposed || polling) return;
    polling = true;
    void Promise.allSettled([
        callDesktop('getLocalServiceStatus').then(value => {
            if (!disposed) status.value = value;
        }).catch(cause => {
            if (!disposed) error.value = cause as FoundationFault;
        }),
        callDesktop('getLocalClientStatus').then(value => {
            if (!disposed) client.value = value;
        }).catch(cause => {
            if (!disposed) clientError.value = cause as FoundationFault;
        }),
    ]).finally(() => { polling = false; });
}

function operate(action: 'startLocalService' | 'stopLocalService' | 'refreshLocalService'): void {
    if (busy.value || disposed) return;
    if (action !== 'refreshLocalService' && (launchingClient.value || client.value?.blocksServiceShutdown)) return;
    if (action === 'startLocalService' && !status.value?.canStart) return;
    if (action === 'stopLocalService' && !status.value?.canStop) return;
    busy.value = action;
    error.value = null;
    void callDesktop(action).then(value => {
        if (!disposed) status.value = value;
    }).catch(cause => {
        if (!disposed) error.value = cause as FoundationFault;
    }).finally(() => {
        if (!disposed) {
            busy.value = '';
            poll();
        }
    });
}

function launchClient(): void {
    if (launchingClient.value || busy.value || disposed || !client.value?.canLaunch) return;
    launchingClient.value = true;
    clientError.value = null;
    void callDesktop('launchLocalClient').then(value => {
        if (!disposed) client.value = value;
    }).catch(cause => {
        if (!disposed) clientError.value = cause as FoundationFault;
    }).finally(() => {
        if (!disposed) {
            launchingClient.value = false;
            poll();
        }
    });
}

function openLogs(): void {
    void callDesktop('openLocalServiceLogs').catch(cause => {
        if (!disposed) error.value = cause as FoundationFault;
    });
}

function onFocus(): void {
    if (!busy.value && !launchingClient.value && status.value?.state === 'READY') operate('refreshLocalService');
}

onMounted(() => {
    poll();
    timer = setInterval(poll, 1000);
    window.addEventListener('focus', onFocus);
});
onUnmounted(() => {
    disposed = true;
    clearInterval(timer);
    window.removeEventListener('focus', onFocus);
});
</script>

<template>
    <UApp :theme="dark ? 'dark' : 'light'">
        <ApServiceConsole
            :state="viewState"
            :can-start="!!status?.canStart"
            :can-stop="!!status?.canStop"
            :busy="!!busy"
            :dark="dark"
            :instance-id="snapshot?.instanceId?.slice(0, 8) ?? null"
            :manifest-short="snapshot?.manifestSha256?.slice(0, 16) ?? null"
            :uptime-label="uptime"
            :expires-label="status?.state === 'READY' ? formatTime(snapshot?.expiresAt) : null"
            target-version="5.3.1 · 307 / 321"
            :save-revision="save?.revision ?? null"
            :transaction-count="save?.transactionCount ?? null"
            :save-updated-label="formatTime(save?.updatedAt)"
            :save-verified="!!save?.verified"
            :endpoints="endpoints"
            :events="events"
            :error-text="error?.detail ?? status?.lastError?.detail ?? null"
            :client-state="client?.state ?? 'idle'"
            :client-can-launch="!!client?.canLaunch"
            :client-busy="launchingClient || ['checking', 'credentials', 'launching'].includes(client?.state ?? '')"
            :client-error-text="clientError?.detail ?? client?.lastError?.detail ?? null"
            :client-started-at-label="formatTime(client?.startedAt)"
            :service-ready="!!status?.serviceReady"
            @start="operate('startLocalService')"
            @stop="operate('stopLocalService')"
            @refresh="operate('refreshLocalService')"
            @theme="dark = $event"
            @components="$emit('components')"
            @launch-client="launchClient"
        >
            <template #environment>
                <div class="service-environment">
                    <ApNotice :tone="status?.configured ? 'success' : 'warning'" :title="status?.configured ? '本机配置已核对' : '本机配置需要处理'">
                        {{ status?.configured ? '每次开服都会校验运行文件与环境，并保留现有账号和游戏进度。' : '请查看运行记录中的配置错误。服务尚未启动。' }}
                    </ApNotice>
                    <dl class="service-environment__facts">
                        <div><dt>运行方式</dt><dd>隔离 Python · 仅本机连接</dd></div>
                        <div><dt>存档</dt><dd>已导入账号快照与后续本地进度</dd></div>
                        <div><dt>单次运行</dt><dd>最长 1 小时，到期正常停服</dd></div>
                        <div><dt>实验客户端</dt><dd>独立 Windows 用户 AGLocalLab</dd></div>
                    </dl>
                    <details class="service-environment__binding">
                        <summary>运行绑定与验收范围</summary>
                        <dl class="service-environment__facts">
                            <div><dt>服务实例</dt><dd>{{ snapshot?.instanceId ?? '尚未启动' }}</dd></div>
                            <div><dt>运行清单</dt><dd>{{ snapshot?.manifestSha256 ?? '尚未生成' }}</dd></div>
                            <div><dt>启动包</dt><dd>{{ snapshot?.profileSha256 ?? '尚未启动' }}</dd></div>
                            <div><dt>大厅验收</dt><dd>按实际客户端试跑记录确认；服务就绪仅表示可以连接</dd></div>
                        </dl>
                    </details>
                    <ApButton variant="secondary" :disabled="!snapshot?.outputDirectory" @click="openLogs">打开本次日志目录</ApButton>
                </div>
            </template>
            <template #materials>
                <FoundationView embedded />
            </template>
        </ApServiceConsole>
    </UApp>
</template>

<style scoped>
.service-environment {
    display: grid;
    gap: var(--ap-space-5);
}
.service-environment__facts {
    margin: 0;
}
.service-environment__facts > div {
    display: grid;
    grid-template-columns: 96px minmax(0, 1fr);
    gap: var(--ap-space-3);
    padding-block: var(--ap-space-3);
    border-bottom: 1px solid var(--ap-color-border);
}
.service-environment__facts dt {
    color: var(--ap-color-muted);
}
.service-environment__facts dd {
    min-width: 0;
    margin: 0;
    overflow-wrap: anywhere;
}
.service-environment__binding summary {
    cursor: pointer;
    color: var(--ap-color-accent);
}
</style>
