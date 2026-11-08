<script setup>
import { computed, reactive, ref, watch } from 'vue';
import {
    AgBadge,
    AgButton,
    AgCard,
    AgEmptyState,
    AgInput,
    AgNotice,
    AgNumberInput,
    AgSelect,
    AgTabs,
    AgTextarea,
} from '../components/ui';
import { useSyntheticEngine } from '../composables/useSyntheticEngine';
import { validateGmInteger, validateGmText } from '../contracts/validation';

const PAGE_SIZE = 20;
const engine = useSyntheticEngine();

const draft = computed(() => engine.activeGmDraft.value);
const activeSaveMeta = computed(() => {
    return engine.savesList.value.find((s) => s.id === engine.activeSaveId.value) ?? null;
});

const mailTouched = reactive({
    title: false,
    sender: false,
    expiryDays: false,
    body: false,
    submitAttempted: false,
});

const msgTouched = reactive({
    characterId: false,
    body: false,
    submitAttempted: false,
});

watch(
    () => engine.activeSaveId.value,
    () => {
        mailTouched.title = false;
        mailTouched.sender = false;
        mailTouched.expiryDays = false;
        mailTouched.body = false;
        mailTouched.submitAttempted = false;
        msgTouched.characterId = false;
        msgTouched.body = false;
        msgTouched.submitAttempted = false;
    },
);

const gmTabs = [
    { id: 'mail', label: '自定义邮件', code: 'MAIL' },
    { id: 'message', label: '修正者消息', code: 'MSG' },
    { id: 'history', label: '发送记录', code: 'HIST' },
];

const categoryOptions = [
    { value: '', label: '全部类别' },
    { value: 'currency', label: '通用货币' },
    { value: 'material', label: '养成材料' },
    { value: 'exp', label: '经验补给' },
    { value: 'gift', label: '修正者好礼' },
    { value: 'bundle', label: '补给礼包' },
];

const characterOptions = computed(() => [
    { value: '', label: '请选择发信修正者…' },
    ...engine.gmCharacters.value.map((c) => ({ value: c.id, label: `${c.name} (#${c.id})` })),
]);

// =========================================================================
// VALIDATION
// =========================================================================
const titleError = computed(() => {
    const val = draft.value.mailTitle;
    if (val === '' && !mailTouched.title && !mailTouched.submitAttempted) {
        return '';
    }
    if (val.length === 0) {
        return '请输入邮件标题。';
    }
    return validateGmText(val, { maxChars: 80, label: '邮件标题' }) ?? '';
});

const senderError = computed(() => {
    const val = draft.value.mailSender;
    if (val === '' && !mailTouched.sender && !mailTouched.submitAttempted) {
        return '';
    }
    if (val.length === 0) {
        return '请输入发件人名称。';
    }
    return validateGmText(val, { maxChars: 40, label: '发件人' }) ?? '';
});

const expiryError = computed(() => {
    return validateGmInteger(draft.value.expiryDays, { min: 1, max: 365, label: '有效期天数' }) ?? '';
});

const bodyError = computed(() => {
    const val = draft.value.mailBody;
    if (val === '' && !mailTouched.body && !mailTouched.submitAttempted) {
        return '';
    }
    if (val.length === 0) {
        return '请输入邮件正文内容。';
    }
    return validateGmText(val, { maxChars: 1000, maxBytes: 4000, label: '邮件正文' }) ?? '';
});

function attachmentQtyError(att) {
    return validateGmInteger(att.count, { min: 1, max: 1_000_000, label: '数量' }) ?? '';
}

const mailHasValidationError = computed(() => {
    const emptyRequired = !draft.value.mailTitle.trim() || !draft.value.mailSender.trim() || !draft.value.mailBody.trim();
    const attInvalid = draft.value.attachments.some((att) => Boolean(attachmentQtyError(att)));
    return emptyRequired
        || Boolean(validateGmText(draft.value.mailTitle, { maxChars: 80, label: '邮件标题' }))
        || Boolean(validateGmText(draft.value.mailSender, { maxChars: 40, label: '发件人' }))
        || Boolean(expiryError.value)
        || Boolean(validateGmText(draft.value.mailBody, { maxChars: 1000, maxBytes: 4000, label: '邮件正文' }))
        || attInvalid;
});

const charSelectError = computed(() => {
    if (!msgTouched.submitAttempted && !msgTouched.characterId) {
        return '';
    }
    return draft.value.characterId ? '' : '请选择发信修正者。';
});

const messageBodyError = computed(() => {
    const val = draft.value.messageBody;
    if (val === '' && !msgTouched.body && !msgTouched.submitAttempted) {
        return '';
    }
    if (val.length === 0) {
        return '请输入修正者消息正文。';
    }
    return validateGmText(val, { maxChars: 1000, maxBytes: 4000, label: '消息正文' }) ?? '';
});

const messageHasValidationError = computed(() => {
    return !draft.value.characterId
        || !draft.value.messageBody.trim()
        || Boolean(validateGmText(draft.value.messageBody, { maxChars: 1000, maxBytes: 4000, label: '消息正文' }));
});

// =========================================================================
// CATALOG FILTER & PAGINATION (FILTER PRESERVED ACROSS VIEW SWITCH & SEND)
// =========================================================================
const filteredItems = computed(() => {
    const q = draft.value.catalogQuery.trim().toLowerCase();
    const cat = draft.value.catalogCategory;
    return engine.gmItems.value.filter((item) => {
        if (cat && item.category !== cat) {
            return false;
        }
        if (q) {
            return item.id.toLowerCase().includes(q) || item.name.toLowerCase().includes(q);
        }
        return true;
    });
});

const totalPages = computed(() => Math.max(1, Math.ceil(filteredItems.value.length / PAGE_SIZE)));

const safePage = computed(() => {
    const p = draft.value.catalogPage;
    if (!Number.isInteger(p) || p < 0) {
        return 0;
    }
    return Math.min(p, totalPages.value - 1);
});

const pageItems = computed(() => {
    const start = safePage.value * PAGE_SIZE;
    return filteredItems.value.slice(start, start + PAGE_SIZE);
});

function updateCatalogQuery(val) {
    draft.value.catalogQuery = val;
    draft.value.catalogPage = 0;
}

function updateCatalogCategory(val) {
    draft.value.catalogCategory = val;
    draft.value.catalogPage = 0;
}

function resetCatalogFilter() {
    draft.value.catalogQuery = '';
    draft.value.catalogCategory = '';
    draft.value.catalogPage = 0;
}

function isAttached(itemId) {
    return draft.value.attachments.some((a) => a.itemId === itemId);
}

function addAttachment(item) {
    if (isAttached(item.id) || draft.value.attachments.length >= 12) {
        return;
    }
    draft.value.attachments.push({
        itemId: item.id,
        name: item.name,
        categoryName: item.categoryName,
        count: 1,
    });
}

function removeAttachment(itemId) {
    draft.value.attachments = draft.value.attachments.filter((a) => a.itemId !== itemId);
}

function clearMailDraft() {
    draft.value.mailTitle = '';
    draft.value.mailSender = 'Masurca Regulus';
    draft.value.mailBody = '';
    draft.value.expiryDays = 30;
    draft.value.attachments = [];
    mailTouched.submitAttempted = false;
}

function handleSendMail() {
    mailTouched.submitAttempted = true;
    mailTouched.title = true;
    mailTouched.sender = true;
    mailTouched.expiryDays = true;
    mailTouched.body = true;
    if (mailHasValidationError.value || !engine.gmWorkspaceReady.value || engine.gmBusy.value) {
        return;
    }
    engine.submitGm({
        kind: 'mail',
        title: draft.value.mailTitle.trim(),
        sender: draft.value.mailSender.trim(),
        body: draft.value.mailBody.trim(),
        expiryDays: draft.value.expiryDays,
        attachments: draft.value.attachments.map((a) => ({ itemId: a.itemId, count: a.count })),
    });
}

function handleSendMessage() {
    msgTouched.submitAttempted = true;
    msgTouched.characterId = true;
    msgTouched.body = true;
    if (messageHasValidationError.value || !engine.gmWorkspaceReady.value || engine.gmBusy.value) {
        return;
    }
    engine.submitGm({
        kind: 'message',
        characterId: draft.value.characterId,
        body: draft.value.messageBody.trim(),
    });
}

function formatTime(ts) {
    return new Date(ts).toLocaleString('zh-CN', {
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
    });
}

const previewCharName = computed(() => {
    return engine.gmCharacters.value.find((c) => c.id === draft.value.characterId)?.name || '尚未选择发信修正者';
});
</script>

<template>
    <div class="gm-view">
        <header class="gm-view__head">
            <div>
                <p class="gm-view__eyebrow ag-mono">03 // ARCHIVE STUDIO · PER-SAVE ISOLATED</p>
                <h1 class="gm-view__title">GM 工作台</h1>
            </div>
            <div class="gm-view__head-actions">
                <AgBadge :tone="engine.gmWorkspaceReady.value ? 'success' : 'warning'">
                    {{ engine.gmWorkspaceReady.value ? '服务已联通可投递' : '离线草稿编辑模式' }}
                </AgBadge>
                <AgButton
                    variant="secondary"
                    size="sm"
                    :busy="engine.gmBusy.value"
                    :disabled="engine.gmBusy.value"
                    @click="engine.refreshGmView"
                >
                    刷新目录与记录
                </AgButton>
            </div>
        </header>

        <!-- Target Save Context Strip -->
        <div class="gm-target-strip">
            <div class="gm-target-strip__item">
                <span class="ag-mono gm-target-strip__label">TARGET ARCHIVE</span>
                <strong class="gm-target-strip__name">{{ activeSaveMeta?.name || '未选定存档' }}</strong>
                <code class="ag-mono gm-target-strip__id">{{ engine.activeSaveId.value }}</code>
            </div>
            <div class="gm-target-strip__rev">
                <span class="ag-mono gm-target-strip__label">REVISION</span>
                <strong class="ag-mono">r{{ engine.saveTelemetry.revision }}</strong>
            </div>
        </div>

        <AgNotice
            v-if="!engine.gmWorkspaceReady.value"
            tone="warning"
            title="当前可离线编辑草稿"
        >
            草稿与筛选条件已按活动存档保留；服务就绪后即可发送至本机存档。
        </AgNotice>

        <AgNotice
            v-if="engine.gmError.value"
            tone="danger"
            title="GM 请求未完成（草稿与筛选条件已保留）"
        >
            {{ engine.gmError.value }}
        </AgNotice>

        <AgNotice
            v-if="engine.gmSuccess.value"
            tone="success"
            title="投递状态"
        >
            {{ engine.gmSuccess.value }}
        </AgNotice>

        <AgTabs v-model="draft.activeTab" :items="gmTabs" label="GM 工作台分页">
            <!-- TAB 1: MAIL COMPOSER + CATALOG + LIVE PREVIEW -->
            <div v-if="draft.activeTab === 'mail'" class="gm-mail-layout">
                <div class="gm-mail-main">
                    <AgCard index-label="MAIL // COMPOSE" title="编辑自定义邮件">
                        <template #action>
                            <AgButton variant="ghost" size="sm" @click="clearMailDraft">
                                清空草稿
                            </AgButton>
                        </template>

                        <div class="gm-form-row">
                            <AgInput
                                v-model="draft.mailTitle"
                                label="邮件标题"
                                placeholder="例如：星枢补给派送"
                                :maxlength="80"
                                :show-count="true"
                                :required="true"
                                :error="titleError"
                                @blur="mailTouched.title = true"
                            />
                            <AgInput
                                v-model="draft.mailSender"
                                label="发件人"
                                placeholder="Masurca Regulus"
                                :maxlength="40"
                                :show-count="true"
                                :required="true"
                                :error="senderError"
                                @blur="mailTouched.sender = true"
                            />
                        </div>

                        <div class="gm-form-meta-row">
                            <AgNumberInput
                                v-model="draft.expiryDays"
                                label="有效期"
                                suffix="天"
                                :min="1"
                                :max="365"
                                :required="true"
                                :error="expiryError"
                                @blur="mailTouched.expiryDays = true"
                            />
                        </div>

                        <AgTextarea
                            v-model="draft.mailBody"
                            label="邮件正文"
                            placeholder="填写邮件正文内容（不能仅为空白字符，限制 1000 字符 / 4000 UTF-8 字节）…"
                            :rows="4"
                            :maxlength="1000"
                            :max-bytes="4000"
                            :required="true"
                            :error="bodyError"
                            @blur="mailTouched.body = true"
                        />

                        <!-- Selected Attachments List -->
                        <section class="gm-attachments" aria-label="已选邮件附件">
                            <header class="gm-attachments__head">
                                <strong>附件清单 ({{ draft.attachments.length }} / 12)</strong>
                                <span class="ag-mono gm-attachments__hint">单项数量须为 1 ~ 1,000,000 整数</span>
                            </header>

                            <ul v-if="draft.attachments.length" class="gm-attachments__list">
                                <li v-for="att in draft.attachments" :key="att.itemId" class="gm-att-row">
                                    <div class="gm-att-row__info">
                                        <span class="ag-mono gm-att-row__id">#{{ att.itemId }}</span>
                                        <strong>{{ att.name }}</strong>
                                    </div>
                                    <div class="gm-att-row__qty">
                                        <AgNumberInput
                                            v-model="att.count"
                                            :label="`#` + att.itemId + ` 数量`"
                                            :min="1"
                                            :max="1000000"
                                            :error="attachmentQtyError(att)"
                                        />
                                    </div>
                                    <AgButton
                                        variant="ghost"
                                        size="sm"
                                        :aria-label="`移除 ${att.name}`"
                                        @click="removeAttachment(att.itemId)"
                                    >
                                        移除
                                    </AgButton>
                                </li>
                            </ul>
                            <p v-else class="gm-attachments__empty">
                                尚未添加附件；可发送纯文本邮件，或从下方物品目录中选择最多 12 种物品。
                            </p>
                        </section>

                        <div class="gm-submit-bar">
                            <AgButton
                                variant="primary"
                                size="lg"
                                :busy="engine.gmBusy.value"
                                :disabled="!engine.gmWorkspaceReady.value || engine.gmBusy.value"
                                @click="handleSendMail"
                            >
                                发送自定义邮件
                            </AgButton>
                            <span v-if="!engine.gmWorkspaceReady.value" class="gm-submit-bar__reason">
                                需先启动本地服务后才可发送；草稿会自动按当前存档保留。
                            </span>
                            <span v-else-if="mailHasValidationError && mailTouched.submitAttempted" class="gm-submit-bar__error">
                                请先修正标红字段后再试。
                            </span>
                        </div>
                    </AgCard>

                    <!-- Catalog Picker -->
                    <AgCard
                        index-label="CATALOG // 2,048 ITEMS"
                        title="物品目录"
                        description="按编号或名称检索，筛选条件在切换标签及发送后保留。"
                    >
                        <div class="gm-catalog-filters">
                            <AgInput
                                :model-value="draft.catalogQuery"
                                label="检索物品编号或名称"
                                placeholder="如：稳定剂 / 10001 / 0042"
                                @update:model-value="updateCatalogQuery"
                            />
                            <AgSelect
                                :model-value="draft.catalogCategory"
                                label="物品分类"
                                :items="categoryOptions"
                                @update:model-value="updateCatalogCategory"
                            />
                        </div>

                        <ul v-if="pageItems.length" class="gm-catalog-list" aria-label="物品目录列表">
                            <li v-for="item in pageItems" :key="item.id" class="gm-catalog-row">
                                <div class="gm-catalog-row__main">
                                    <span class="ag-mono gm-catalog-row__id">#{{ item.id }}</span>
                                    <strong class="gm-catalog-row__name">{{ item.name }}</strong>
                                    <AgBadge size="sm" tone="neutral">{{ item.categoryName }}</AgBadge>
                                </div>
                                <AgButton
                                    :variant="isAttached(item.id) ? 'ghost' : 'secondary'"
                                    size="sm"
                                    :disabled="isAttached(item.id) || draft.attachments.length >= 12"
                                    @click="addAttachment(item)"
                                >
                                    {{ isAttached(item.id) ? '已加入附件' : '+ 加入附件' }}
                                </AgButton>
                            </li>
                        </ul>
                        <AgEmptyState
                            v-else
                            title="未匹配到符合条件的物品"
                            description="可尝试清空搜索关键字或切换全部分类。"
                        >
                            <template #action>
                                <AgButton variant="secondary" size="sm" @click="resetCatalogFilter">
                                    重置目录筛选
                                </AgButton>
                            </template>
                        </AgEmptyState>

                        <footer class="gm-pager">
                            <span class="ag-mono gm-pager__info">
                                第 {{ safePage + 1 }} / {{ totalPages }} 页 · 匹配 {{ filteredItems.length }} 项
                            </span>
                            <div class="gm-pager__btns">
                                <AgButton
                                    variant="secondary"
                                    size="sm"
                                    :disabled="safePage <= 0"
                                    @click="draft.catalogPage = Math.max(0, safePage - 1)"
                                >
                                    上一页
                                </AgButton>
                                <AgButton
                                    variant="secondary"
                                    size="sm"
                                    :disabled="safePage >= totalPages - 1"
                                    @click="draft.catalogPage = Math.min(totalPages - 1, safePage + 1)"
                                >
                                    下一页
                                </AgButton>
                            </div>
                        </footer>
                    </AgCard>
                </div>

                <!-- Live Asymmetric Editorial Preview Column -->
                <aside class="gm-preview" aria-label="邮件效果即时预览">
                    <AgCard index-label="PREVIEW // DISPATCH SHEET" title="投递单即时预览" :accent="true">
                        <div class="gm-preview-sheet">
                            <div class="gm-preview-sheet__row">
                                <span class="ag-mono">FROM</span>
                                <strong>{{ draft.mailSender.trim() || '（未填发件人）' }}</strong>
                            </div>
                            <div class="gm-preview-sheet__row">
                                <span class="ag-mono">SUBJECT</span>
                                <strong>{{ draft.mailTitle.trim() || '（未填标题）' }}</strong>
                            </div>
                            <div class="gm-preview-sheet__row">
                                <span class="ag-mono">EXPIRY</span>
                                <strong class="ag-mono">
                                    {{ typeof draft.expiryDays === 'number' && Number.isInteger(draft.expiryDays) ? `${draft.expiryDays} DAYS` : '待修正' }}
                                </strong>
                            </div>
                            <div class="gm-preview-sheet__body">
                                {{ draft.mailBody.trim() || '正文内容将在此按信函版式实时预览…' }}
                            </div>
                            <div class="gm-preview-sheet__atts">
                                <span class="ag-mono">ATTACHMENTS ({{ draft.attachments.length }})</span>
                                <div v-if="draft.attachments.length" class="gm-preview-chips">
                                    <AgBadge v-for="att in draft.attachments" :key="att.itemId" size="sm" tone="telemetry">
                                        {{ att.name }} ×{{ att.count ?? '?' }}
                                    </AgBadge>
                                </div>
                                <span v-else class="gm-preview-sheet__none">无附带物品</span>
                            </div>
                        </div>
                    </AgCard>
                </aside>
            </div>

            <!-- TAB 2: CHARACTER MESSAGE -->
            <div v-else-if="draft.activeTab === 'message'" class="gm-msg-layout">
                <AgCard
                    index-label="COMMS // MODIFIER"
                    title="以选定修正者身份发送消息"
                    description="以选定修正者身份，向当前本地管理员发送消息。"
                >
                    <AgSelect
                        v-model="draft.characterId"
                        label="发信修正者"
                        :items="characterOptions"
                        :required="true"
                        @update:model-value="msgTouched.characterId = true"
                    />
                    <p v-if="charSelectError" class="gm-inline-err" role="alert">{{ charSelectError }}</p>

                    <AgTextarea
                        v-model="draft.messageBody"
                        label="消息正文"
                        placeholder="填写修正者向本地管理员发送的消息正文（不能仅为空白字符）…"
                        :rows="5"
                        :maxlength="1000"
                        :max-bytes="4000"
                        :required="true"
                        :error="messageBodyError"
                        @blur="msgTouched.body = true"
                    />

                    <div class="gm-submit-bar">
                        <AgButton
                            variant="primary"
                            size="lg"
                            aria-label="以选定修正者身份发送消息到当前本地存档"
                            :busy="engine.gmBusy.value"
                            :disabled="!engine.gmWorkspaceReady.value || engine.gmBusy.value"
                            @click="handleSendMessage"
                        >
                            以修正者身份发送
                        </AgButton>
                        <span v-if="!engine.gmWorkspaceReady.value" class="gm-submit-bar__reason">
                            等待本地服务就绪后发送。
                        </span>
                    </div>
                </AgCard>

                <AgCard index-label="PREVIEW // SIGNAL" title="修正者来信即时预览" :accent="true">
                    <div class="gm-preview-sheet">
                        <div class="gm-preview-sheet__row">
                            <span class="ag-mono">FROM · 发信修正者</span>
                            <strong>{{ previewCharName }}</strong>
                        </div>
                        <div class="gm-preview-sheet__row">
                            <span class="ag-mono">TO · 投递目标</span>
                            <strong>当前本地管理员 · 活动存档</strong>
                        </div>
                        <div class="gm-preview-sheet__body">
                            {{ draft.messageBody.trim() || '消息正文将在此处即时呈现…' }}
                        </div>
                    </div>
                </AgCard>
            </div>

            <!-- TAB 3: HISTORY LEDGER -->
            <div v-else class="gm-history-wrap">
                <AgCard index-label="LEDGER // SENT RECORDS" title="GM 发送记录">
                    <div v-if="engine.gmHistory.value.length" class="gm-table-wrap">
                        <table class="gm-table" aria-label="GM 发送历史记录表">
                            <thead>
                                <tr>
                                    <th>类型</th>
                                    <th class="gm-table__summary-col">摘要</th>
                                    <th>投递时间</th>
                                    <th>落盘状态</th>
                                </tr>
                            </thead>
                            <tbody>
                                <tr v-for="rec in engine.gmHistory.value" :key="rec.id">
                                    <td>
                                        <AgBadge size="sm" :tone="rec.kind === 'mail' ? 'accent' : 'telemetry'">
                                            {{ rec.kind === 'mail' ? '邮件' : '修正者消息' }}
                                        </AgBadge>
                                    </td>
                                    <td class="gm-table__summary">{{ rec.title }}</td>
                                    <td class="ag-mono">{{ formatTime(rec.createdAt) }}</td>
                                    <td>
                                        <AgBadge size="sm" tone="success">已写入存档</AgBadge>
                                    </td>
                                </tr>
                            </tbody>
                        </table>
                    </div>
                    <AgEmptyState
                        v-else
                        title="暂无发送记录"
                        description="成功发送自定义邮件或修正者消息后，这里会保留摘要记录。"
                    />
                </AgCard>
            </div>
        </AgTabs>
    </div>
</template>

<style scoped>
.gm-view {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-4);
}

.gm-view__head {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: var(--ag-space-3);
    padding-bottom: var(--ag-space-3);
    border-bottom: 1px solid var(--ag-border);
}

.gm-view__eyebrow {
    margin: 0 0 4px;
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.gm-view__title {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: var(--ag-text-h1);
    font-weight: 600;
}

.gm-view__head-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--ag-space-2);
}

.gm-target-strip {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: var(--ag-space-3);
    padding: 10px 14px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-surface);
}

.gm-target-strip__item {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    min-width: 0;
    gap: 8px 12px;
}

.gm-target-strip__label {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.1em;
}

.gm-target-strip__name {
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
    overflow-wrap: anywhere;
}

.gm-target-strip__id {
    color: var(--ag-ink-faint);
    font-size: var(--ag-text-micro);
    overflow-wrap: anywhere;
}

.gm-target-strip__rev {
    display: flex;
    align-items: baseline;
    gap: 8px;
}

.gm-mail-layout {
    display: grid;
    min-width: 0;
    grid-template-columns: minmax(0, 1.7fr) minmax(260px, 1fr);
    gap: var(--ag-space-4);
    align-items: start;
}

.gm-mail-main {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-4);
}

.gm-form-row {
    display: grid;
    min-width: 0;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--ag-space-3);
}

.gm-form-meta-row {
    max-width: 220px;
}

.gm-attachments {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-3);
    padding: var(--ag-space-3);
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-recessed);
}

.gm-attachments__head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 8px;
    font-size: var(--ag-text-xs);
}

.gm-attachments__hint {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.gm-attachments__list {
    display: grid;
    gap: 8px;
    margin: 0;
    padding: 0;
    list-style: none;
}

.gm-att-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px 14px;
    padding: 10px 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-elevated);
}

.gm-att-row__info {
    display: grid;
    min-width: 140px;
    flex: 1 1 180px;
    gap: 2px;
}

.gm-att-row__id {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.gm-att-row__qty {
    flex: 0 0 180px;
    min-width: 150px;
}

.gm-attachments__empty {
    margin: 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.gm-submit-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--ag-space-3);
}

.gm-submit-bar__reason {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.gm-submit-bar__error {
    color: var(--ag-danger);
    font-size: var(--ag-text-xs);
}

.gm-catalog-filters {
    display: grid;
    min-width: 0;
    grid-template-columns: minmax(0, 1.4fr) minmax(160px, 1fr);
    gap: var(--ag-space-3);
}

.gm-catalog-list {
    display: grid;
    min-width: 0;
    gap: 6px;
    margin: 0;
    padding: 0;
    list-style: none;
}

.gm-catalog-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px 12px;
    padding: 8px 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-recessed);
}

.gm-catalog-row__main {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    min-width: 0;
    gap: 8px;
}

.gm-catalog-row__id {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.gm-catalog-row__name {
    font-size: var(--ag-text-sm);
    color: var(--ag-ink-primary);
}

.gm-pager {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: var(--ag-space-3);
    padding-top: var(--ag-space-2);
    border-top: 1px solid var(--ag-border);
}

.gm-pager__info {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.gm-pager__btns {
    display: flex;
    gap: var(--ag-space-2);
}

.gm-preview {
    position: sticky;
    top: 112px;
}

.gm-preview-sheet {
    display: grid;
    gap: 12px;
}

.gm-preview-sheet__row {
    display: grid;
    gap: 3px;
    padding-bottom: 8px;
    border-bottom: 1px solid var(--ag-border);
}

.gm-preview-sheet__row span {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.08em;
}

.gm-preview-sheet__body {
    padding: 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-recessed);
    font-size: var(--ag-text-sm);
    color: var(--ag-ink-secondary);
    line-height: 1.65;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
}

.gm-preview-sheet__atts {
    display: grid;
    gap: 6px;
}

.gm-preview-sheet__atts > span:first-child {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.gm-preview-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
}

.gm-preview-sheet__none {
    color: var(--ag-ink-faint);
    font-size: var(--ag-text-xs);
}

.gm-msg-layout {
    display: grid;
    min-width: 0;
    grid-template-columns: minmax(0, 1.4fr) minmax(240px, 1fr);
    gap: var(--ag-space-4);
    align-items: start;
}

.gm-inline-err {
    margin: -8px 0 0;
    color: var(--ag-danger);
    font-size: var(--ag-text-xs);
}

.gm-table-wrap {
    overflow-x: auto;
    min-width: 0;
}

.gm-table {
    width: 100%;
    border-collapse: collapse;
    font-size: var(--ag-text-sm);
}

.gm-table th,
.gm-table td {
    padding: 10px 12px;
    border-bottom: 1px solid var(--ag-border);
    text-align: left;
    vertical-align: middle;
}

.gm-table th {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    font-weight: 600;
    white-space: nowrap;
}

.gm-table__summary-col,
.gm-table__summary {
    min-width: 190px;
}

@media (max-width: 1060px) {
    .gm-mail-layout,
    .gm-msg-layout {
        grid-template-columns: minmax(0, 1fr);
    }

    .gm-preview {
        position: static;
    }
}

@media (max-width: 640px) {
    .gm-form-row,
    .gm-catalog-filters {
        grid-template-columns: minmax(0, 1fr);
    }
}
</style>