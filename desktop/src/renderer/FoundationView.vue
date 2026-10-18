<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue';
import { UApp, UAppBar, UButton, UChip, UContainer, UListItem, UProgressLinear, UTable } from '@lingyzh/ui';
import { UList } from './ui/library-list';
import { ApButton, ApCard, ApNotice } from './ui';
import { callDesktop } from './api/desktop';
import type { BundleReport, EnvironmentInfo, FoundationFault, RuntimeStatus } from '../shared/contracts';
import type { ClientInventory } from '../shared/client-contracts';

defineEmits<{ components: [] }>();
const props = withDefaults(defineProps<{ embedded?: boolean }>(), { embedded: false });
const isDark = ref(false);
const environment = ref<EnvironmentInfo | null>(null);
const status = ref<RuntimeStatus | null>(null);
const directory = ref('');
const report = ref<BundleReport | null>(null);
const clientDirectory = ref('');
const clientInventory = ref<ClientInventory | null>(null);
const error = ref<FoundationFault | null>(null);
const busy = ref('');
let polling = false;
let timer: ReturnType<typeof setInterval> | undefined;
let disposed = false;

async function refresh(): Promise<void> {
    if (busy.value || polling || disposed) return;
    polling = true;
    try {
        status.value = await callDesktop('getStatus');
    } catch (cause) {
        if (!disposed) error.value = cause as FoundationFault;
    } finally {
        polling = false;
    }
}

async function operate(action: 'startService' | 'stopService' | 'chooseBundle' | 'inspectBundle'): Promise<void> {
    if (busy.value) return;
    busy.value = action;
    error.value = null;
    try {
        if (action === 'startService' || action === 'stopService') {
            status.value = await callDesktop(action);
        } else if (action === 'chooseBundle') {
            const selection = await callDesktop(action);
            if (selection) {
                directory.value = selection.directory;
                report.value = null;
            }
        } else {
            report.value = await callDesktop(action);
        }
    } catch (cause) {
        error.value = cause as FoundationFault;
    } finally {
        busy.value = '';
        await refresh();
    }
}

onMounted(async () => {
    try {
        environment.value = await callDesktop('getEnvironment');
    } catch (cause) {
        error.value = cause as FoundationFault;
    }
    await refresh();
    if (!disposed) timer = setInterval(() => { void refresh(); }, 2000);
});
onUnmounted(() => { disposed = true; clearInterval(timer); });

function inspectClient(action: 'chooseClient' | 'inspectClient'): void {
    if (busy.value) return;
    busy.value = action;
    error.value = null;
    const operation = action === 'chooseClient'
        ? callDesktop('chooseClient').then(selection => {
            if (selection) {
                clientDirectory.value = selection.directory;
                clientInventory.value = null;
            }
        })
        : callDesktop('inspectClient').then(inventory => { clientInventory.value = inventory; });
    void operation.catch(cause => { error.value = cause as FoundationFault; })
        .finally(() => { busy.value = ''; });
}
</script>

<template>
    <component
        :is="props.embedded ? 'section' : UApp"
        class="foundation-root"
        :class="{ 'foundation-root--embedded': props.embedded }"
        v-bind="props.embedded ? {} : { theme: isDark ? 'dark' : 'light', fullHeight: true }"
    >
        <UAppBar v-if="!props.embedded" title="Masurca Regulus" density="comfortable" :fixed="false" flat border>
            <template #append>
                <UButton variant="text" color="primary" @click="$emit('components')">组件预览</UButton>
                <UButton variant="text" color="primary" @click="isDark = !isDark">切换主题</UButton>
            </template>
        </UAppBar>
        <main class="foundation-view__scroll" :class="{ 'foundation-view__scroll--embedded': props.embedded }">
            <UContainer class="foundation-content" :max-width="1120">
                <component :is="props.embedded ? 'h2' : 'h1'" class="foundation-title">客户端兼容接入</component>
                <p class="foundation-subtitle">Vue 3 · Electron · TypeScript</p>
                <ApNotice tone="neutral" title="只读材料检查" class="foundation-notice">
                    为材料校验启动独立诊断进程；游戏开服请使用服务总览。
                </ApNotice>
                <ApNotice v-if="error" tone="danger" :title="error.code" class="foundation-notice">{{ error.detail }}</ApNotice>
                <div class="foundation-grid">
                    <div class="foundation-grid__environment">
                        <ApCard title="运行环境" description="当前桌面进程的实际版本">
                            <UList v-if="environment" :items="[]" :selectable="false" :activatable="false">
                                <UListItem title="Electron" :subtitle="environment.electron" />
                                <UListItem title="Node.js" :subtitle="environment.node" />
                                <UListItem title="平台" :subtitle="`${environment.platform} / ${environment.architecture}`" />
                                <UListItem title="底座版本" :subtitle="environment.appVersion" />
                            </UList>
                            <UProgressLinear v-else indeterminate label="正在读取运行环境" />
                        </ApCard>
                    </div>
                    <div class="foundation-grid__service">
                        <ApCard title="诊断服务" description="桌面进程拥有的独立 TypeScript 服务">
                            <UChip class="foundation-status" :tone="status?.state === 'READY' ? 'success' : 'neutral'">
                                {{ status?.state ?? '读取中' }}
                            </UChip>
                            <p class="foundation-detail">
                                实例：{{ status?.instanceId ?? '未启动' }}
                            </p>
                            <ApNotice v-if="status?.lastError" tone="danger" :title="status.lastError.code" class="foundation-notice">
                                {{ status.lastError.detail }}
                            </ApNotice>
                            <div class="foundation-actions">
                                <ApButton :busy="busy === 'startService'" :disabled="!!busy || status?.state === 'READY'" @click="operate('startService')">{{ props.embedded ? '启动诊断进程' : '启动服务' }}</ApButton>
                                <ApButton variant="secondary" :busy="busy === 'stopService'" :disabled="!!busy || !status?.instanceId" @click="operate('stopService')">{{ props.embedded ? '停止诊断进程' : '停止服务' }}</ApButton>
                            </div>
                        </ApCard>
                    </div>
                    <div class="foundation-grid__wide">
                        <ApCard title="当前客户端" description="只读识别版本和关键文件，核对 scripts64 与当前索引">
                            <p class="foundation-detail">{{ clientDirectory || '尚未选择客户端目录' }}</p>
                            <div class="foundation-actions foundation-actions--spaced">
                                <ApButton variant="secondary" :busy="busy === 'chooseClient'" :disabled="!!busy" @click="inspectClient('chooseClient')">选择客户端</ApButton>
                                <ApButton :busy="busy === 'inspectClient'" :disabled="!!busy || !clientDirectory || status?.state !== 'READY'" @click="inspectClient('inspectClient')">识别当前材料</ApButton>
                            </div>
                            <template v-if="clientInventory">
                                <ApNotice tone="warning" title="材料已识别，大厅未验证" class="foundation-notice">
                                    此结果仅核验索引、核心文件和协议脚本；完整资源、SDK 与实际登录仍待验证。
                                </ApNotice>
                                <UList :items="[]" :selectable="false" :activatable="false">
                                    <UListItem title="索引声明版本" :subtitle="`${clientInventory.identity.versionName} · app ${clientInventory.identity.appVersion} / resource ${clientInventory.identity.buildCode}`" />
                                    <UListItem title="资源条目" :subtitle="String(clientInventory.index.entryCount)" />
                                    <UListItem title="索引 SHA-256" :subtitle="clientInventory.index.sha256" />
                                    <UListItem title="scripts64 SHA-256" :subtitle="clientInventory.scripts.sha256" />
                                    <UListItem v-for="candidate in clientInventory.indexCandidates" :key="candidate.path"
                                        :title="candidate.canonicalMatch ? '与当前索引一致' : '其他候选索引'" :subtitle="candidate.path" />
                                </UList>
                            </template>
                        </ApCard>
                    </div>
                    <div class="foundation-grid__wide">
                        <ApCard title="制品检查" description="读取 manifest、校验 SHA-256 与协议引用闭包">
                            <p class="foundation-detail">{{ directory || '尚未选择制品目录' }}</p>
                            <div class="foundation-actions foundation-actions--spaced">
                                <ApButton variant="secondary" :busy="busy === 'chooseBundle'" :disabled="!!busy" @click="operate('chooseBundle')">选择目录</ApButton>
                                <ApButton :busy="busy === 'inspectBundle'" :disabled="!!busy || !directory || status?.state !== 'READY'" @click="operate('inspectBundle')">执行检查</ApButton>
                            </div>
                            <UTable v-if="report" label="制品检查结果" density="comfortable">
                                <tbody>
                                    <tr><th>制品标识</th><td>{{ report.tupleId }}</td></tr>
                                    <tr><th>清单声明状态</th><td>{{ report.state }}</td></tr>
                                    <tr><th>已核验文件</th><td>{{ report.artifactsVerified }}</td></tr>
                                    <tr><th>制品齐全</th><td>{{ report.manifestComplete ? '是' : '否' }}</td></tr>
                                    <tr><th>业务就绪</th><td>未验证</td></tr>
                                    <tr v-for="issue in report.issues" :key="issue"><th>待补齐</th><td>{{ issue }}</td></tr>
                                </tbody>
                            </UTable>
                        </ApCard>
                    </div>
                </div>
            </UContainer>
        </main>
    </component>
</template>

<style scoped>
.foundation-root {
    display: grid;
    width: 100%;
    height: 100%;
    min-width: 0;
    min-height: 0;
    grid-template-rows: auto minmax(0, 1fr);
    overflow: hidden;
    background: var(--ap-color-page);
    color: var(--ap-color-text);
}

.foundation-root--embedded {
    display: block;
    height: auto;
    overflow: visible;
    background: transparent;
    color: inherit;
}

.foundation-view__scroll {
    min-width: 0;
    min-height: 0;
    overflow: auto;
    overscroll-behavior: contain;
}

.foundation-view__scroll--embedded {
    overflow: visible;
}

.foundation-content {
    padding: 32px 24px 40px;
}

.foundation-title {
    margin: 0 0 8px;
    font-family: var(--ap-console-font-editorial);
    font-size: 30px;
    font-weight: 600;
    line-height: 1.2;
}

.foundation-root--embedded .foundation-title {
    font-size: 20px;
}

.foundation-subtitle {
    margin: 0 0 24px;
    color: var(--ap-color-muted);
}

.foundation-notice {
    margin-bottom: 24px;
}

.foundation-grid {
    display: grid;
    min-width: 0;
    grid-template-columns: repeat(12, minmax(0, 1fr));
    gap: 20px;
}

.foundation-grid__environment {
    grid-column: span 5;
    min-width: 0;
}

.foundation-grid__service {
    grid-column: span 7;
    min-width: 0;
}

.foundation-grid__wide {
    grid-column: 1 / -1;
    min-width: 0;
}

.foundation-status {
    margin-bottom: 16px;
}

.foundation-detail {
    margin: 0 0 16px;
    overflow-wrap: anywhere;
}

.foundation-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
}

.foundation-actions--spaced {
    margin-bottom: 16px;
}

@media (max-width: 760px) {
    .foundation-content {
        padding: 24px 16px 32px;
    }

    .foundation-grid__environment,
    .foundation-grid__service {
        grid-column: 1 / -1;
    }
}
</style>
