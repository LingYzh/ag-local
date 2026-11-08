<script setup lang="ts">
import type { BundleReport, EnvironmentInfo, FoundationFault, RuntimeStatus } from '../../shared/contracts';
import type { ClientInventory } from '../../shared/client-contracts';
import AgPathPlate from './AgPathPlate.vue';
import ApBadge from './ApBadge.vue';
import ApButton from './ApButton.vue';
import ApCard from './ApCard.vue';
import ApEmptyState from './ApEmptyState.vue';
import ApNotice from './ApNotice.vue';

const props = withDefaults(defineProps<{
    environment: EnvironmentInfo | null;
    status: RuntimeStatus | null;
    directory: string;
    report: BundleReport | null;
    clientDirectory: string;
    clientInventory: ClientInventory | null;
    error: FoundationFault | null;
    busy?: string;
}>(), { busy: '' });

const emit = defineEmits<{
    start: [];
    stop: [];
    'choose-client': [];
    'inspect-client': [];
    'choose-bundle': [];
    'inspect-bundle': [];
}>();
</script>

<template>
    <section class="ap-diagnostics" aria-label="独立只读材料诊断">
        <ApNotice tone="telemetry" title="只读材料检查">
            为材料校验启动独立诊断进程；游戏开服请使用指挥台。检查不会更改客户端绑定或存档。
        </ApNotice>
        <ApNotice v-if="props.error" tone="danger" :title="props.error.code">{{ props.error.detail }}</ApNotice>
        <div class="ap-diagnostics__grid">
            <ApCard index="01 // HOST" title="运行环境" description="当前桌面进程的实际版本">
                <dl v-if="props.environment" class="ap-diagnostics__facts">
                    <div><dt>Electron</dt><dd>{{ props.environment.electron }}</dd></div>
                    <div><dt>Node.js</dt><dd>{{ props.environment.node }}</dd></div>
                    <div><dt>平台</dt><dd>{{ props.environment.platform }} / {{ props.environment.architecture }}</dd></div>
                    <div><dt>底座版本</dt><dd>{{ props.environment.appVersion }}</dd></div>
                </dl>
                <p v-else role="status">正在读取运行环境…</p>
            </ApCard>
            <ApCard index="02 // INSPECTOR" title="诊断服务" description="与游戏服务分开的只读检查进程">
                <ApBadge :tone="props.status?.state === 'READY' ? 'success' : 'neutral'">{{ props.status?.state ?? '读取中' }}</ApBadge>
                <p class="ap-diagnostics__detail ag-mono">实例：{{ props.status?.instanceId ?? '未启动' }}</p>
                <ApNotice v-if="props.status?.lastError && props.status.lastError.code !== props.error?.code" tone="danger" :title="props.status.lastError.code">
                    {{ props.status.lastError.detail }}
                </ApNotice>
                <div class="ap-diagnostics__actions">
                    <ApButton :busy="props.busy === 'startService'" :disabled="!!props.busy || props.status?.state === 'READY'" @click="emit('start')">启动诊断进程</ApButton>
                    <ApButton variant="secondary" :busy="props.busy === 'stopService'" :disabled="!!props.busy || !props.status?.instanceId" @click="emit('stop')">停止诊断进程</ApButton>
                </div>
            </ApCard>
            <ApCard class="ap-diagnostics__wide" index="03 // CLIENT INVENTORY" title="当前客户端" description="只读识别版本、索引与 scripts64 文件">
                <AgPathPlate :path="props.clientDirectory" label="诊断客户端目录" empty-text="尚未选择客户端目录" />
                <div class="ap-diagnostics__actions">
                    <ApButton variant="secondary" :busy="props.busy === 'chooseClient'" :disabled="!!props.busy" @click="emit('choose-client')">选择客户端</ApButton>
                    <ApButton :busy="props.busy === 'inspectClient'" :disabled="!!props.busy || !props.clientDirectory || props.status?.state !== 'READY'" @click="emit('inspect-client')">识别当前材料</ApButton>
                </div>
                <template v-if="props.clientInventory">
                    <ApNotice tone="warning" title="材料已识别，大厅未验证">
                        此结果仅核验索引、核心文件和协议脚本；完整资源、SDK 与实际登录仍按客户端试跑记录确认。
                    </ApNotice>
                    <dl class="ap-diagnostics__facts">
                        <div><dt>索引声明版本</dt><dd>{{ props.clientInventory.identity.versionName }} · app {{ props.clientInventory.identity.appVersion }} / resource {{ props.clientInventory.identity.buildCode }}</dd></div>
                        <div><dt>资源条目</dt><dd>{{ props.clientInventory.index.entryCount }}</dd></div>
                        <div><dt>索引 SHA-256</dt><dd class="ag-mono">{{ props.clientInventory.index.sha256 }}</dd></div>
                        <div><dt>scripts64 SHA-256</dt><dd class="ag-mono">{{ props.clientInventory.scripts.sha256 }}</dd></div>
                    </dl>
                    <AgPathPlate
                        v-for="candidate in props.clientInventory.indexCandidates"
                        :key="candidate.path"
                        :path="candidate.path"
                        :label="candidate.canonicalMatch ? '与当前索引一致' : '其他候选索引'"
                    />
                </template>
            </ApCard>
            <ApCard class="ap-diagnostics__wide" index="04 // ARTIFACT CLOSURE" title="制品检查" description="核验 manifest、SHA-256 与协议引用闭包">
                <AgPathPlate :path="props.directory" label="制品材料目录" empty-text="尚未选择制品目录" />
                <div class="ap-diagnostics__actions">
                    <ApButton variant="secondary" :busy="props.busy === 'chooseBundle'" :disabled="!!props.busy" @click="emit('choose-bundle')">选择目录</ApButton>
                    <ApButton :busy="props.busy === 'inspectBundle'" :disabled="!!props.busy || !props.directory || props.status?.state !== 'READY'" @click="emit('inspect-bundle')">执行检查</ApButton>
                </div>
                <template v-if="props.report">
                    <ApNotice tone="warning" title="摘要检查不等同业务验收">摘要齐全不代表大厅或业务通过；业务就绪仍为未验证。</ApNotice>
                    <dl class="ap-diagnostics__facts" aria-label="制品检查结果">
                        <div><dt>制品标识</dt><dd>{{ props.report.tupleId }}</dd></div>
                        <div><dt>清单声明状态</dt><dd>{{ props.report.state }}</dd></div>
                        <div><dt>已核验文件</dt><dd>{{ props.report.artifactsVerified }}</dd></div>
                        <div><dt>制品齐全</dt><dd>{{ props.report.manifestComplete ? '是' : '否' }}</dd></div>
                        <div><dt>业务就绪</dt><dd>未验证</dd></div>
                        <div v-for="issue in props.report.issues" :key="issue"><dt>待补齐</dt><dd>{{ issue }}</dd></div>
                    </dl>
                </template>
                <ApEmptyState v-else title="尚无检查结果" description="选择制品目录后执行只读检查，报告会保留在当前工作区。" />
            </ApCard>
        </div>
    </section>
</template>

<style scoped>
.ap-diagnostics {
    display: grid;
    gap: var(--ag-space-5);
    min-width: 0;
}

.ap-diagnostics__grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--ag-space-5);
    min-width: 0;
}

.ap-diagnostics__wide {
    grid-column: 1 / -1;
}

.ap-diagnostics :deep(.ap-card__body) {
    display: grid;
    gap: var(--ag-space-4);
}

.ap-diagnostics__detail {
    margin: 0;
    overflow-wrap: anywhere;
    font-size: var(--ag-text-sm);
    color: var(--ag-ink-muted);
}

.ap-diagnostics__actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--ag-space-3);
}

.ap-diagnostics__facts {
    margin: 0;
    min-width: 0;
    font-size: var(--ag-text-sm);
}

.ap-diagnostics__facts > div {
    display: grid;
    grid-template-columns: 130px minmax(0, 1fr);
    gap: var(--ag-space-3);
    padding-block: var(--ag-space-3);
    border-bottom: 1px solid var(--ag-border);
}

.ap-diagnostics__facts dt {
    color: var(--ag-ink-muted);
}

.ap-diagnostics__facts dd {
    min-width: 0;
    margin: 0;
    overflow-wrap: anywhere;
}

@media (max-width: 820px) {
    .ap-diagnostics__grid {
        grid-template-columns: minmax(0, 1fr);
    }
}

@media (max-width: 520px) {
    .ap-diagnostics__facts > div {
        grid-template-columns: minmax(0, 1fr);
        gap: var(--ag-space-1);
    }
}
</style>
