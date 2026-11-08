<script setup>
import { computed, ref } from 'vue';
import {
    AgBadge,
    AgButton,
    AgCard,
    AgEmptyState,
    AgInput,
    AgNotice,
    AgPathPlate,
    AgProgressTrack,
} from '../components/ui';
import { useSyntheticEngine } from '../composables/useSyntheticEngine';
import { validateSaveName } from '../contracts/validation';

const engine = useSyntheticEngine();
const newSaveTouched = ref(false);

const activeSaveName = computed(() => {
    const found = engine.savesList.value.find((s) => s.id === engine.activeSaveId.value);
    return found ? found.name : '未选中';
});

const pendingClientStatus = computed(() => {
    if (!engine.clientPendingDirectory.value) {
        return { tone: 'neutral', text: '无待提交改动' };
    }
    if (!engine.clientPendingVersion.value) {
        return { tone: 'warning', text: '未识别目录 · 禁止保存' };
    }
    return { tone: 'pending', text: `已识别待保存 (${engine.clientPendingVersion.value})` };
});

const newSaveNameValue = computed({
    get() {
        return engine.saveManager.pendingPreparation
            ? engine.saveManager.pendingPreparation.name
            : engine.saveManager.newSaveName;
    },
    set(val) {
        if (!engine.saveManager.pendingPreparation) {
            engine.saveManager.newSaveName = val;
            newSaveTouched.value = true;
        }
    },
});

const newSaveNameError = computed(() => {
    if (!engine.saveManager.isCreating && !engine.saveManager.pendingPreparation) {
        return '';
    }
    if (engine.saveManager.pendingPreparation) {
        return '';
    }
    if (!newSaveTouched.value && engine.saveManager.newSaveName.trim() !== '') {
        return '';
    }
    return validateSaveName(engine.saveManager.newSaveName) ?? '';
});

function toggleCreateForm() {
    if (!engine.canEditEnvironment.value || engine.saveManager.pendingPreparation || engine.settingsBusy.value) {
        return;
    }
    engine.saveManager.isCreating = !engine.saveManager.isCreating;
    engine.saveManager.errorText = null;
}

function handleCreateSubmit() {
    newSaveTouched.value = true;
    engine.createSave(false);
}
</script>

<template>
    <div class="env-view">
        <header class="env-view__head">
            <div>
                <p class="env-view__eyebrow ag-mono">02 // ENVIRONMENT & ARCHIVES</p>
                <h1 class="env-view__title">环境与存档</h1>
            </div>
            <div class="env-view__head-meta">
                <AgBadge :tone="engine.canEditEnvironment.value ? 'success' : 'warning'">
                    {{ engine.canEditEnvironment.value ? '可编辑配置' : '运行时只读锁定' }}
                </AgBadge>
                <span class="ag-mono env-view__active-label">当前活动存档：{{ activeSaveName }}</span>
            </div>
        </header>

        <AgNotice
            v-if="engine.environmentLockReason.value"
            tone="warning"
            title="当前处于只读保护状态"
        >
            {{ engine.environmentLockReason.value }}
        </AgNotice>

        <!-- Client Directory Binding Card -->
        <AgCard
            index-label="CLIENT // DIRECTORY BINDING"
            title="客户端目录绑定"
            description="选择官服客户端目录并显式保存后生效。"
        >
            <template #action>
                <AgBadge :tone="pendingClientStatus.tone">
                    {{ pendingClientStatus.text }}
                </AgBadge>
            </template>

            <div class="env-paths">
                <AgPathPlate
                    label="已保存正式目录"
                    :path="engine.clientSavedDirectory.value"
                    status="verified"
                    :status-text="engine.clientSavedVersion.value"
                />

                <AgPathPlate
                    label="待保存选择（未提交前不影响正式运行与切换存档）"
                    :path="engine.clientPendingDirectory.value || ''"
                    empty-text="尚未选择待变更目录；点击下方“选择客户端目录”预览变更。"
                    :status="engine.clientPendingDirectory.value ? (engine.clientPendingVersion.value ? 'pending' : 'warning') : 'neutral'"
                    :status-text="pendingClientStatus.text"
                />
            </div>

            <AgNotice
                v-if="engine.clientPendingDirectory.value && !engine.clientPendingVersion.value"
                tone="danger"
                title="目录未通过版本识别"
            >
                所选目录缺少受支持的官服客户端关键文件，不能保存为正式目录；请重新选择完整客户端目录或撤销选择。
            </AgNotice>

            <AgNotice
                v-if="engine.clientSettingError.value"
                tone="danger"
                title="客户端设置保存失败"
            >
                {{ engine.clientSettingError.value }}
            </AgNotice>

            <div class="env-actions">
                <AgButton
                    variant="secondary"
                    :busy="engine.clientSettingState.value === 'checking'"
                    :disabled="!engine.canEditEnvironment.value || engine.settingsBusy.value"
                    @click="engine.pickPendingClient('recognized')"
                >
                    选择客户端目录
                </AgButton>
                <AgButton
                    variant="ghost"
                    size="sm"
                    :disabled="!engine.canEditEnvironment.value || engine.settingsBusy.value"
                    @click="engine.pickPendingClient('long')"
                >
                    选择长路径示例
                </AgButton>
                <AgButton
                    variant="ghost"
                    size="sm"
                    :disabled="!engine.canEditEnvironment.value || engine.settingsBusy.value"
                    @click="engine.pickPendingClient('unknown')"
                >
                    模拟未识别目录
                </AgButton>
                <div class="env-actions__commit">
                    <AgButton
                        v-if="engine.clientPendingDirectory.value"
                        variant="ghost"
                        :disabled="!engine.canEditEnvironment.value || engine.settingsBusy.value"
                        @click="engine.cancelPendingClient"
                    >
                        撤销待保存选择
                    </AgButton>
                    <AgButton
                        variant="primary"
                        :busy="engine.clientSettingState.value === 'saving'"
                        :disabled="!engine.canEditEnvironment.value || engine.settingsBusy.value || !engine.clientPendingDirectory.value || !engine.clientPendingVersion.value"
                        @click="engine.savePendingClient"
                    >
                        保存客户端路径
                    </AgButton>
                </div>
            </div>
        </AgCard>

        <!-- Save Manager Card -->
        <AgCard
            index-label="ARCHIVE // SAVE LEDGER"
            title="本地存档管理"
            description="切换、导入已有存档或初始化新的本地存档。"
        >
            <template #action>
                <AgButton
                    variant="ghost"
                    size="sm"
                    :busy="engine.saveManager.loading"
                    :disabled="engine.settingsBusy.value"
                    @click="engine.refreshSaves"
                >
                    刷新列表
                </AgButton>
                <AgButton
                    variant="secondary"
                    size="sm"
                    :disabled="!engine.canEditEnvironment.value || engine.settingsBusy.value || Boolean(engine.saveManager.pendingPreparation)"
                    @click="engine.addExistingSave(false)"
                >
                    添加已有存档
                </AgButton>
                <AgButton
                    variant="secondary"
                    size="sm"
                    :disabled="!engine.canEditEnvironment.value || engine.settingsBusy.value || Boolean(engine.saveManager.pendingPreparation)"
                    @click="toggleCreateForm"
                >
                    {{ engine.saveManager.isCreating ? '收起新建表单' : '新建存档' }}
                </AgButton>
            </template>

            <!-- Locked Pending Preparation Recovery Banner -->
            <AgNotice
                v-if="engine.saveManager.pendingPreparation"
                tone="warning"
                title="检测到上次未完成的新建存档准备"
            >
                <p class="env-pending-copy">
                    系统确认阶段中断；原始参数（名称：<strong class="ag-mono">{{ engine.saveManager.pendingPreparation.name }}</strong>，
                    {{ engine.saveManager.pendingPreparation.skipPrologue ? '跳过序章' : '保留序章' }}）已锁定保护，请继续完成以免参数不一致。
                </p>
                <template #action>
                    <AgButton
                        variant="primary"
                        size="sm"
                        :busy="engine.saveManager.busy"
                        :disabled="!engine.canEditEnvironment.value || engine.settingsBusy.value"
                        @click="engine.createSave(false)"
                    >
                        继续创建存档
                    </AgButton>
                </template>
            </AgNotice>

            <AgNotice
                v-if="engine.saveManager.errorText"
                tone="danger"
                title="存档操作提示"
            >
                {{ engine.saveManager.errorText }}
            </AgNotice>

            <AgProgressTrack
                v-if="engine.saveManager.progress"
                :stage="engine.saveManager.stage || '正在处理存档'"
                :percent="engine.saveManager.progress.percent"
                :detail="engine.saveManager.progress.detail"
                :elapsed-seconds="engine.saveManager.progress.elapsedSeconds"
                :status="engine.saveManager.errorText ? 'failed' : 'active'"
            />

            <!-- New Save Creation Drawer/Form -->
            <section
                v-if="engine.saveManager.isCreating || engine.saveManager.pendingPreparation"
                class="env-create-box"
                aria-label="新建存档表单"
            >
                <div class="env-create-box__head">
                    <span class="ag-mono env-create-box__tag">NEW SAVE // INITIALIZE</span>
                    <strong>创建本地新存档</strong>
                </div>

                <div class="env-create-box__grid">
                    <AgInput
                        v-model="newSaveNameValue"
                        label="存档名称"
                        placeholder="请输入 1~60 字存档名称"
                        :maxlength="60"
                        :show-count="true"
                        :required="true"
                        :error="newSaveNameError"
                        :disabled="!engine.canEditEnvironment.value || engine.settingsBusy.value || Boolean(engine.saveManager.pendingPreparation)"
                    />

                    <div class="env-data-dir">
                        <AgPathPlate
                            label="新存档父位置（仅影响新创建存档，不会迁移既有存档）"
                            :path="engine.dataDirectory.value"
                            status="neutral"
                        />
                        <AgButton
                            variant="ghost"
                            size="sm"
                            :disabled="!engine.canEditEnvironment.value || engine.settingsBusy.value || Boolean(engine.saveManager.pendingPreparation)"
                            @click="engine.chooseDataDirectory"
                        >
                            更换新存档位置
                        </AgButton>
                    </div>
                </div>

                <label class="env-checkbox">
                    <input
                        v-model="engine.saveManager.skipPrologue"
                        type="checkbox"
                        :disabled="!engine.canEditEnvironment.value || engine.settingsBusy.value || Boolean(engine.saveManager.pendingPreparation)"
                    />
                    <span>跳过序章并从主大厅开始</span>
                </label>

                <div class="env-create-box__actions">
                    <AgButton
                        variant="primary"
                        :busy="engine.saveManager.busy"
                        :disabled="!engine.canEditEnvironment.value || engine.settingsBusy.value || Boolean(newSaveNameError) || Boolean(engine.saveManager.pendingPreparation)"
                        @click="handleCreateSubmit"
                    >
                        创建并写入存档
                    </AgButton>
                    <AgButton
                        variant="ghost"
                        size="sm"
                        :disabled="!engine.canEditEnvironment.value || engine.settingsBusy.value || Boolean(engine.saveManager.pendingPreparation)"
                        @click="engine.createSave(true)"
                    >
                        模拟确认中断并锁定恢复
                    </AgButton>
                    <AgButton
                        variant="ghost"
                        size="sm"
                        :disabled="!engine.canEditEnvironment.value || engine.settingsBusy.value || Boolean(engine.saveManager.pendingPreparation)"
                        @click="engine.addExistingSave(true)"
                    >
                        模拟添加重复存档错误
                    </AgButton>
                </div>
            </section>

            <!-- Save List -->
            <ul v-if="engine.savesList.value.length" class="env-saves" aria-label="本地存档列表">
                <li
                    v-for="save in engine.savesList.value"
                    :key="save.id"
                    class="env-save-row"
                    :class="{ 'env-save-row--active': save.id === engine.activeSaveId.value }"
                >
                    <div class="env-save-row__main">
                        <div class="env-save-row__badges">
                            <AgBadge v-if="save.id === engine.activeSaveId.value" size="sm" tone="accent">
                                当前活动
                            </AgBadge>
                            <AgBadge size="sm" tone="neutral">
                                {{ save.origin === 'inherited' ? '继承存档' : '新建存档' }}
                            </AgBadge>
                            <AgBadge v-if="save.metadataError" size="sm" tone="warning">
                                元数据部分异常
                            </AgBadge>
                        </div>

                        <strong class="env-save-row__name">{{ save.name }}</strong>
                        <code class="ag-mono env-save-row__id">{{ save.id }}</code>

                        <div class="env-save-row__meta">
                            <span>昵称：{{ save.nickname || '档案昵称暂不可读取' }}</span>
                            <span>等级：{{ typeof save.level === 'number' ? `Lv.${save.level}` : '等级暂不可读取' }}</span>
                            <span>最近更新：{{ save.updatedLabel }}</span>
                        </div>
                    </div>

                    <div class="env-save-row__cta">
                        <AgButton
                            :variant="save.id === engine.activeSaveId.value ? 'ghost' : 'secondary'"
                            size="sm"
                            :disabled="save.id === engine.activeSaveId.value || !engine.canEditEnvironment.value || engine.settingsBusy.value || Boolean(engine.saveManager.pendingPreparation)"
                            @click="engine.activateSave(save.id)"
                        >
                            {{ save.id === engine.activeSaveId.value ? '当前使用中' : '切换至此存档' }}
                        </AgButton>
                    </div>
                </li>
            </ul>
            <AgEmptyState
                v-else
                title="暂无本地存档"
                description="请添加已有官方存档或创建一个新存档。"
            />
        </AgCard>

        <!-- Independent Log Directory Card -->
        <AgCard
            index-label="LOGS // DIAGNOSTIC OUTPUT"
            title="本次运行日志目录"
            description="随时定位本地运行日志文件夹。"
        >
            <AgNotice
                v-if="engine.logsError.value"
                tone="danger"
                title="日志目录访问失败"
            >
                {{ engine.logsError.value }}
            </AgNotice>

            <div class="env-logs-row">
                <AgPathPlate
                    label="运行日志目录"
                    path="D:\MasurcaRegulus\logs\session-20261108"
                    status="neutral"
                />
                <div class="env-logs-row__actions">
                    <AgButton
                        variant="secondary"
                        :busy="engine.logsBusy.value"
                        :disabled="engine.logsBusy.value"
                        @click="engine.openLogFolder(false)"
                    >
                        打开本次日志目录
                    </AgButton>
                    <AgButton
                        variant="ghost"
                        size="sm"
                        :disabled="engine.logsBusy.value"
                        @click="engine.openLogFolder(true)"
                    >
                        模拟日志打开失败
                    </AgButton>
                </div>
            </div>
        </AgCard>
    </div>
</template>

<style scoped>
.env-view {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-5);
}

.env-view__head {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: var(--ag-space-3);
    padding-bottom: var(--ag-space-3);
    border-bottom: 1px solid var(--ag-border);
}

.env-view__eyebrow {
    margin: 0 0 4px;
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.env-view__title {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: var(--ag-text-h1);
    font-weight: 600;
}

.env-view__head-meta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--ag-space-3);
}

.env-view__active-label {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    max-width: 34ch;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.env-paths {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-3);
}

.env-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--ag-space-2);
}

.env-actions__commit {
    margin-left: auto;
    display: flex;
    flex-wrap: wrap;
    gap: var(--ag-space-2);
}

.env-pending-copy {
    margin: 0;
}

.env-create-box {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-4);
    padding: var(--ag-space-4);
    border: 1px solid var(--ag-border-strong);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-recessed);
}

.env-create-box__head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: var(--ag-space-2);
}

.env-create-box__tag {
    color: var(--ag-telemetry);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.1em;
}

.env-create-box__grid {
    display: grid;
    min-width: 0;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--ag-space-4);
    align-items: start;
}

.env-data-dir {
    display: grid;
    min-width: 0;
    justify-items: start;
    gap: 8px;
}

.env-checkbox {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    font-size: var(--ag-text-sm);
    color: var(--ag-ink-primary);
    cursor: pointer;
}

.env-checkbox input {
    width: 16px;
    height: 16px;
    accent-color: var(--ag-accent);
}

.env-create-box__actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--ag-space-2);
}

.env-saves {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-3);
    margin: 0;
    padding: 0;
    list-style: none;
}

.env-save-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: var(--ag-space-3);
    padding: var(--ag-space-4);
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-recessed);
    transition: border-color var(--ag-duration-fast) ease;
}

.env-save-row--active {
    border-color: var(--ag-border-accent);
    background: color-mix(in srgb, var(--ag-accent-soft) 50%, var(--ag-bg-elevated));
}

.env-save-row__main {
    display: grid;
    min-width: 0;
    flex: 1 1 260px;
    gap: 5px;
}

.env-save-row__badges {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
}

.env-save-row__name {
    font-size: var(--ag-text-body);
    color: var(--ag-ink-primary);
    overflow-wrap: anywhere;
}

.env-save-row__id {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    overflow-wrap: anywhere;
}

.env-save-row__meta {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 16px;
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
}

.env-save-row__cta {
    flex: 0 0 auto;
}

.env-logs-row {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-3);
}

.env-logs-row__actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--ag-space-2);
}

@media (max-width: 780px) {
    .env-create-box__grid {
        grid-template-columns: minmax(0, 1fr);
    }

    .env-actions__commit {
        margin-left: 0;
    }
}
</style>