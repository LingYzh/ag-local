<script setup lang="ts">
import { computed } from 'vue'
import ApBadge from './ApBadge.vue'
import ApButton from './ApButton.vue'
import ApCard from './ApCard.vue'
import ApIcon from './ApIcon.vue'
import ApNotice from './ApNotice.vue'
import type { ApBadgeTone } from './ApBadge.vue'

export type ApClientLaunchState =
    | 'idle'
    | 'checking'
    | 'credentials'
    | 'launching'
    | 'running'
    | 'closed'
    | 'cancelled'
    | 'failed'
    | 'unknown'

interface Props {
    state: ApClientLaunchState
    canLaunch: boolean
    busy?: boolean
    errorText?: string | null
    startedAtLabel?: string | null
    serviceReady: boolean
}

const props = withDefaults(defineProps<Props>(), {
    busy: false,
    errorText: null,
    startedAtLabel: null,
})

const emit = defineEmits<{
    launch: []
}>()

const lockedStates: ApClientLaunchState[] = ['checking', 'credentials', 'launching', 'running', 'unknown']

const canLaunchNow = computed(() => {
    return props.canLaunch
        && props.serviceReady
        && !props.busy
        && !lockedStates.includes(props.state)
})

const stateLabel = computed(() => {
    const labels: Record<ApClientLaunchState, string> = {
        idle: '待启动',
        checking: '正在检查',
        credentials: '等待凭据',
        launching: '正在启动',
        running: '运行中',
        closed: '已关闭',
        cancelled: '已取消',
        failed: '需要处理',
        unknown: '状态未知',
    }
    return labels[props.state]
})

const stateTone = computed<ApBadgeTone>(() => {
    if (props.state === 'running') return 'success'
    if (props.state === 'failed') return 'danger'
    if (props.state === 'unknown') return 'warning'
    if (props.state === 'checking' || props.state === 'credentials' || props.state === 'launching') return 'telemetry'
    return 'neutral'
})

const stateDescription = computed(() => {
    if (props.state === 'checking') return '正在检查客户端启动条件。'
    if (props.state === 'credentials') return '请只在 Windows 系统凭据窗口内完成验证。'
    if (props.state === 'launching') return '正在启动本地客户端，请稍候。'
    if (props.state === 'running') return '客户端已启动，可在游戏窗口继续登录。'
    if (props.state === 'closed') {
        return props.serviceReady
            ? '客户端已关闭，可以按需单独启动。'
            : '服务尚未就绪，请先启动服务，再启动客户端。'
    }
    if (props.state === 'cancelled') {
        return props.serviceReady
            ? '上次启动已取消。'
            : '上次启动已取消；请先启动服务，再启动客户端。'
    }
    if (props.state === 'failed') return '客户端启动未完成。修复问题后可重新尝试。'
    if (props.state === 'unknown') return '为避免重复启动，请先检查客户端窗口并确认游戏状态。'
    return props.serviceReady
        ? '服务已就绪，可以单独启动本地客户端。'
        : '服务尚未就绪，请先启动服务，再启动客户端。'
})

function requestLaunch() {
    if (!canLaunchNow.value) return
    emit('launch')
}
</script>

<template>
    <ApCard
        class="ap-client-launcher"
        surface="surface"
        :aria-busy="props.busy || undefined"
    >
        <div class="ap-client-launcher__layout">
            <div class="ap-client-launcher__copy">
                <div class="ap-client-launcher__heading">
                    <span class="ap-client-launcher__code ag-mono">CLIENT</span>
                    <h2>游戏客户端</h2>
                    <ApBadge :tone="stateTone" :pulse="props.state === 'launching' || props.state === 'credentials'">
                        {{ stateLabel }}
                    </ApBadge>
                </div>
                <p class="ap-client-launcher__description">{{ stateDescription }}</p>
                <p class="ap-client-launcher__local-note">
                    按当前实例的配置启动客户端；本界面不接收或保存 Windows 口令。
                </p>
                <p v-if="props.state === 'running' && props.startedAtLabel" class="ap-client-launcher__started-at ag-mono">
                    <ApIcon name="clock" :size="15" />
                    <span>运行开始</span>
                    <strong>{{ props.startedAtLabel }}</strong>
                </p>
            </div>

            <div class="ap-client-launcher__actions">
                <ApButton
                    :busy="props.busy"
                    :disabled="!canLaunchNow"
                    @click="requestLaunch"
                >
                    <ApIcon name="play" :size="16" />
                    启动客户端
                </ApButton>
            </div>
        </div>

        <ApNotice
            v-if="props.errorText"
            class="ap-client-launcher__notice"
            tone="danger"
            title="客户端启动未完成"
        >
            {{ props.errorText }}
        </ApNotice>
        <ApNotice
            v-else-if="props.state === 'credentials'"
            class="ap-client-launcher__notice"
            tone="warning"
            title="Windows 系统凭据窗口"
        >
            只在系统窗口输入凭据。请勿在此控制台或聊天中提供密码。
        </ApNotice>
        <ApNotice
            v-else-if="props.state === 'running'"
            class="ap-client-launcher__notice"
            tone="warning"
            title="请先正常退出游戏客户端"
        >
            请在游戏内正常退出并关闭客户端后，再停止服务或关闭管理窗口。
        </ApNotice>
        <ApNotice
            v-else-if="props.state === 'unknown'"
            class="ap-client-launcher__notice"
            tone="warning"
            title="客户端状态尚未确认"
        >
            先检查游戏窗口并正常退出；确认客户端已关闭后，再停止服务或再次启动客户端。
        </ApNotice>
    </ApCard>
</template>

<style scoped>
.ap-client-launcher {
    min-width: 0;
}

.ap-client-launcher__layout {
    display: flex;
    min-width: 0;
    align-items: center;
    justify-content: space-between;
    gap: 24px;
}

.ap-client-launcher__copy {
    min-width: 0;
}

.ap-client-launcher__heading {
    display: flex;
    flex-wrap: wrap;
    min-width: 0;
    align-items: center;
    gap: 10px;
}

.ap-client-launcher__code {
    padding: 2px 6px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-xs);
    background: var(--ag-bg-recessed);
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.1em;
}

.ap-client-launcher__heading h2 {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: 1.12rem;
    font-weight: 600;
}

.ap-client-launcher__description {
    margin: 8px 0 0;
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
    line-height: 1.5;
}

.ap-client-launcher__local-note {
    margin: 4px 0 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    line-height: 1.5;
}

.ap-client-launcher__started-at {
    display: flex;
    align-items: center;
    gap: 6px;
    margin: 9px 0 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-client-launcher__started-at strong {
    color: var(--ag-ink-primary);
    font-weight: 600;
}

.ap-client-launcher__actions {
    display: flex;
    flex: 0 0 auto;
    align-items: center;
}

.ap-client-launcher__actions :deep(.ap-button) {
    min-width: 164px;
}

.ap-client-launcher__notice {
    margin-top: 14px;
}

@media (max-width: 680px) {
    .ap-client-launcher__layout {
        align-items: flex-start;
        flex-direction: column;
        gap: 14px;
    }

    .ap-client-launcher__actions {
        width: 100%;
    }

    .ap-client-launcher__actions :deep(.ap-button) {
        width: 100%;
        min-width: 0;
    }
}
</style>
