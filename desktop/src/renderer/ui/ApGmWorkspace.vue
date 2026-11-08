<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import BrandMark from '../design-system/BrandMark.vue'
import AgInput from './AgInput.vue'
import AgNumberInput from './AgNumberInput.vue'
import AgSelect from './AgSelect.vue'
import AgTextarea from './AgTextarea.vue'
import ApBadge from './ApBadge.vue'
import ApButton from './ApButton.vue'
import ApCard from './ApCard.vue'
import ApEmptyState from './ApEmptyState.vue'
import ApGmItemCatalog from './ApGmItemCatalog.vue'
import ApIcon from './ApIcon.vue'
import ApNotice from './ApNotice.vue'
import ApTabs from './ApTabs.vue'
import type { GmCatalogItem, GmCharacterOption, GmHistoryEntry, GmSubmitPayload, GmWorkspaceTab } from './gm-types'

interface Props {
    embedded?: boolean
    ready: boolean
    busy?: boolean
    revision?: number | null
    items: GmCatalogItem[]
    characters: GmCharacterOption[]
    history: GmHistoryEntry[]
    error?: string | null
    success?: string | null
    canRefresh?: boolean
    saveKey?: string | null
    targetSaveName?: string | null
}

interface AttachmentDraft {
    key: number
    itemId: string
    num: number | null
}

interface GmDraftSnapshot {
    activeTab: GmWorkspaceTab
    mailTitle: string
    mailSender: string
    mailBody: string
    expiryDays: number | null
    attachments: AttachmentDraft[]
    characterId: string
    messageBody: string
    catalogQuery: string
    catalogCategory: string
    catalogPage: number
}

const props = withDefaults(defineProps<Props>(), {
    embedded: false,
    busy: false,
    revision: null,
    error: null,
    success: null,
    canRefresh: undefined,
    saveKey: null,
    targetSaveName: null,
})

const emit = defineEmits<{
    submit: [payload: GmSubmitPayload]
    refresh: []
}>()

const tabs = [
    { id: 'mail', label: '自定义邮件', code: '01' },
    { id: 'message', label: '修正者消息', code: '02' },
    { id: 'history', label: '发送记录', code: '03' },
]

const encoder = typeof TextEncoder !== 'undefined' ? new TextEncoder() : null
const activeTab = ref<GmWorkspaceTab>('mail')
const mailTitle = ref('')
const mailSender = ref('Masurca Regulus')
const mailBody = ref('')
const expiryDays = ref<number | null>(30)
const attachments = ref<AttachmentDraft[]>([])
const characterId = ref('')
const messageBody = ref('')
const catalogQuery = ref('')
const catalogCategory = ref('')
const catalogPage = ref(0)
const submissionLocked = ref(false)
let nextAttachmentKey = 1
const draftCache = new Map<string, GmDraftSnapshot>()

function captureDraft(): GmDraftSnapshot {
    return {
        activeTab: activeTab.value,
        mailTitle: mailTitle.value,
        mailSender: mailSender.value,
        mailBody: mailBody.value,
        expiryDays: expiryDays.value,
        attachments: attachments.value.map((row) => ({ ...row })),
        characterId: characterId.value,
        messageBody: messageBody.value,
        catalogQuery: catalogQuery.value,
        catalogCategory: catalogCategory.value,
        catalogPage: catalogPage.value,
    }
}

function restoreDraft(snapshot?: GmDraftSnapshot): void {
    activeTab.value = snapshot?.activeTab ?? 'mail'
    mailTitle.value = snapshot?.mailTitle ?? ''
    mailSender.value = snapshot?.mailSender ?? 'Masurca Regulus'
    mailBody.value = snapshot?.mailBody ?? ''
    expiryDays.value = snapshot?.expiryDays ?? 30
    attachments.value = snapshot ? snapshot.attachments.map((row) => ({ ...row })) : []
    characterId.value = snapshot?.characterId ?? ''
    messageBody.value = snapshot?.messageBody ?? ''
    catalogQuery.value = snapshot?.catalogQuery ?? ''
    catalogCategory.value = snapshot?.catalogCategory ?? ''
    catalogPage.value = snapshot?.catalogPage ?? 0
}

watch(
    () => props.saveKey ?? null,
    (nextKey, prevKey) => {
        if (prevKey && nextKey && prevKey !== nextKey) {
            draftCache.set(prevKey, captureDraft())
            restoreDraft(draftCache.get(nextKey))
            submissionLocked.value = false
        }
    },
)

const formDisabled = computed(() => props.busy || submissionLocked.value)
const refreshDisabled = computed(() => props.busy || !(props.canRefresh ?? props.ready))

const CONTROL_CHARS_RE = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F-\u009F]/u
const BARE_CR_RE = /\r(?!\n)/u

function byteLength(value: string): number {
    return encoder ? encoder.encode(value).length : value.length
}

function validateGmText(value: string, maxChars: number, label: string, maxBytes?: number): string {
    if (value.length > 0 && !value.trim()) {
        return `${label}不能只包含空格。`
    }
    if (CONTROL_CHARS_RE.test(value) || BARE_CR_RE.test(value)) {
        return `${label}包含不支持的控制字符，请清除后重试。`
    }
    const charLen = [...value].length
    if (charLen > maxChars) {
        return `${label}最多允许 ${maxChars} 个字符（当前 ${charLen} 字）。`
    }
    if (maxBytes !== undefined) {
        const bytes = byteLength(value)
        if (bytes > maxBytes) {
            return `${label}超出 ${maxBytes} UTF-8 字节上限（当前 ${bytes} B），请精简后再发送。`
        }
    }
    return ''
}

const mailTitleError = computed(() => validateGmText(mailTitle.value, 80, '邮件标题'))

const mailSenderError = computed(() => {
    if (!mailSender.value.trim()) {
        return '请填写发件人。'
    }
    return validateGmText(mailSender.value, 40, '发件人')
})

const expiryError = computed(() => {
    if (
        Number.isInteger(expiryDays.value)
        && expiryDays.value !== null
        && expiryDays.value >= 1
        && expiryDays.value <= 365
    ) {
        return ''
    }
    return '有效天数须为 1 到 365 的整数。'
})

const mailBodyBytes = computed(() => byteLength(mailBody.value))
const mailBodyError = computed(() => validateGmText(mailBody.value, 1000, '正文', 4000))

const messageBodyBytes = computed(() => byteLength(messageBody.value))
const messageBodyError = computed(() => validateGmText(messageBody.value, 1000, '消息正文', 4000))

function quantityError(value: number | null): string {
    return Number.isInteger(value) && value !== null && value >= 1 && value <= 1_000_000
        ? ''
        : '数量须为 1 到 1,000,000 的整数。'
}

const selectedItemIds = computed(() => attachments.value.map((attachment) => attachment.itemId).filter(Boolean))
const itemById = computed(() => new Map(props.items.map((item) => [item.id, item])))

function selectAttachment(item: GmCatalogItem): void {
    if (formDisabled.value || selectedItemIds.value.includes(item.id) || selectedItemIds.value.length >= 12) return
    const empty = attachments.value.find((attachment) => !attachment.itemId)
    if (empty) {
        empty.itemId = item.id
    } else if (attachments.value.length < 12) {
        attachments.value.push({ key: nextAttachmentKey++, itemId: item.id, num: 1 })
    }
}

const characterOptions = computed(() => {
    return [
        { value: '', label: '请选择发信修正者' },
        ...props.characters.map((character) => ({
            value: character.id,
            label: character.name,
        })),
    ]
})

const mailAttachmentPreview = computed(() => {
    return attachments.value
        .filter((attachment) => attachment.itemId)
        .map((attachment) => {
            const item = itemById.value.get(attachment.itemId)
            return {
                id: attachment.itemId,
                name: item?.name ?? '目录中的物品',
                num: attachment.num,
            }
        })
})

const selectedCharacter = computed(() => {
    return props.characters.find((character) => character.id === characterId.value) ?? null
})

const mailFormValid = computed(() => {
    const validExpiry = !expiryError.value
    const validAttachments = attachments.value.every((attachment) => !attachment.itemId || !quantityError(attachment.num))
    const chosenIds = attachments.value.map((attachment) => attachment.itemId).filter(Boolean)
    const uniqueAttachments = new Set(chosenIds).size === chosenIds.length && chosenIds.length <= 12

    return Boolean(
        mailTitle.value.trim()
        && !mailTitleError.value
        && mailSender.value.trim()
        && !mailSenderError.value
        && mailBody.value.trim()
        && !mailBodyError.value
        && validExpiry
        && validAttachments
        && uniqueAttachments,
    )
})

const messageFormValid = computed(() => {
    return Boolean(characterId.value && messageBody.value.trim() && !messageBodyError.value)
})

const canSubmitMail = computed(() => props.ready && !formDisabled.value && mailFormValid.value)
const canSubmitMessage = computed(() => props.ready && !formDisabled.value && messageFormValid.value)

function removeAttachment(key: number): void {
    if (formDisabled.value) return
    attachments.value = attachments.value.filter((attachment) => attachment.key !== key)
}

function releaseSubmissionLockIfUnclaimed(): void {
    window.setTimeout(() => {
        if (!props.busy) {
            submissionLocked.value = false
        }
    }, 700)
}

function submitMail(): void {
    if (!canSubmitMail.value) return

    const payload: GmSubmitPayload = {
        kind: 'mail',
        title: mailTitle.value.trim(),
        sender: mailSender.value.trim(),
        body: mailBody.value.trim(),
        expiryDays: expiryDays.value as number,
        attachments: attachments.value
            .filter((attachment) => attachment.itemId)
            .map((attachment) => ({
                id: attachment.itemId,
                num: attachment.num as number,
            })),
    }

    submissionLocked.value = true
    emit('submit', payload)
    releaseSubmissionLockIfUnclaimed()
}

function submitMessage(): void {
    if (!canSubmitMessage.value) return

    const payload: GmSubmitPayload = {
        kind: 'message',
        characterId: characterId.value,
        body: messageBody.value.trim(),
    }

    submissionLocked.value = true
    emit('submit', payload)
    releaseSubmissionLockIfUnclaimed()
}

watch(
    () => props.busy,
    (busy) => {
        if (!busy) {
            submissionLocked.value = false
        }
    },
)

function historyKindLabel(entry: GmHistoryEntry): string {
    return entry.kind === 'mail' ? '邮件' : '修正者消息'
}

function historyTime(createdAt: number): string {
    return new Intl.DateTimeFormat('zh-HK', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: false,
    }).format(new Date(createdAt))
}

function historyResultLabel(delivery: GmHistoryEntry['delivery']): string {
    return delivery === 'saved' ? '已保存' : '未完成'
}
</script>

<template>
    <div
        class="ap-gm-workspace"
        :class="{ 'ap-gm-workspace--embedded': props.embedded, 'ag-grid-backdrop': !props.embedded }"
    >
        <header v-if="!props.embedded" class="ap-gm-workspace__masthead">
            <div class="ap-gm-workspace__masthead-inner">
                <div class="ap-gm-workspace__brand">
                    <BrandMark :active="props.ready" />
                    <div class="ap-gm-workspace__brand-copy">
                        <span class="ap-gm-workspace__wordmark">MASURCA REGULUS</span>
                        <small class="ag-mono">LOCAL GAME MASTER</small>
                    </div>
                </div>
                <div class="ap-gm-workspace__masthead-meta">
                    <span class="ap-gm-workspace__edition ag-mono">ARCHIVE // STUDIO</span>
                    <ApBadge :tone="props.ready ? 'success' : 'warning'">
                        {{ props.ready ? '存档已就绪' : '离线编辑' }}
                    </ApBadge>
                </div>
            </div>
        </header>

        <div class="ap-gm-workspace__body">
            <main class="ap-gm-workspace__editor" aria-label="GM 工作台编辑区">
                <div class="ap-gm-workspace__intro">
                    <div>
                        <p class="ap-gm-workspace__eyebrow ag-mono">GM // LOCAL ARCHIVE</p>
                        <h1>GM 工作台</h1>
                        <p>管理系统邮件与修正者消息，并查看本地发送记录。</p>
                    </div>
                    <div class="ap-gm-workspace__intro-right">
                        <div class="ap-gm-workspace__revision">
                            <span class="ag-mono">{{ props.targetSaveName ? `TARGET · ${props.targetSaveName}` : 'ARCHIVE REV' }}</span>
                            <strong class="ag-mono">{{ props.revision === null ? '—' : 'REV ' + props.revision }}</strong>
                        </div>
                        <ApButton variant="secondary" size="sm" :disabled="refreshDisabled" :busy="props.busy" @click="emit('refresh')">
                            刷新目录与记录
                        </ApButton>
                    </div>
                </div>

                <ApNotice
                    v-if="props.error"
                    class="ap-gm-workspace__feedback"
                    tone="danger"
                    title="操作未完成"
                >
                    {{ props.error }}
                </ApNotice>
                <ApNotice
                    v-else-if="props.success"
                    class="ap-gm-workspace__feedback"
                    tone="success"
                    title="操作完成"
                >
                    {{ props.success }}
                </ApNotice>
                <ApNotice
                    v-else-if="!props.ready"
                    class="ap-gm-workspace__feedback"
                    tone="neutral"
                    title="当前可离线编辑"
                >
                    草稿会保留在当前界面；发送操作需要本地存档就绪。
                </ApNotice>

                <ApTabs
                    v-model="activeTab"
                    :items="tabs"
                    label="GM 工作台功能"
                >
                    <template #default="{ activeId }">
                        <section v-if="activeId === 'mail'" class="ap-gm-workspace__tab-panel">
                            <div class="ap-gm-workspace__section-heading">
                                <div>
                                    <p class="ap-gm-workspace__eyebrow ag-mono">MAIL COMPOSITION</p>
                                    <h2>自定义邮件</h2>
                                </div>
                                <span class="ap-gm-workspace__section-note ag-mono">TARGET · LOCAL ARCHIVE</span>
                            </div>

                            <ApCard
                                class="ap-gm-workspace__form-card"
                                index="01"
                                title="邮件内容"
                                description="撰写标题、发件人和正文，设置邮件有效期。"
                            >
                                <div class="ap-gm-workspace__form-stack">
                                    <AgInput
                                        v-model="mailTitle"
                                        label="邮件标题"
                                        placeholder="输入邮件标题"
                                        :maxlength="80"
                                        show-count
                                        required
                                        :disabled="formDisabled"
                                        :error="mailTitleError"
                                    />
                                    <div class="ap-gm-workspace__form-row">
                                        <AgInput
                                            v-model="mailSender"
                                            label="发件人"
                                            placeholder="输入发件人名称"
                                            :maxlength="40"
                                            show-count
                                            required
                                            :disabled="formDisabled"
                                            :error="mailSenderError"
                                        />
                                        <AgNumberInput
                                            v-model="expiryDays"
                                            label="有效天数"
                                            :min="1"
                                            :max="365"
                                            :step="1"
                                            suffix="天"
                                            required
                                            :disabled="formDisabled"
                                            :error="expiryError"
                                        />
                                    </div>
                                    <AgTextarea
                                        v-model="mailBody"
                                        label="邮件正文"
                                        placeholder="写下要发送给玩家的内容"
                                        :rows="5"
                                        :max-chars="1000"
                                        :max-bytes="4000"
                                        required
                                        :disabled="formDisabled"
                                        :error="mailBodyError"
                                    />
                                </div>
                            </ApCard>

                            <ApCard
                                class="ap-gm-workspace__form-card"
                                index="02"
                                title="附件"
                                description="按名称、ID 或分类查找物品，最多添加 12 项附件。"
                            >
                                <div v-if="props.items.length" class="ap-gm-workspace__attachment-list">
                                    <div
                                        v-for="attachment in attachments"
                                        :key="attachment.key"
                                        class="ap-gm-workspace__attachment-row"
                                    >
                                        <div class="ap-gm-workspace__attachment-item ap-gm-workspace__selected-item">
                                            <strong>{{ itemById.get(attachment.itemId)?.name ?? '请从下方目录添加物品' }}</strong>
                                            <small v-if="attachment.itemId" class="ag-mono">
                                                ID {{ attachment.itemId }} · {{ itemById.get(attachment.itemId)?.categoryName ?? '其他物品' }}
                                            </small>
                                        </div>
                                        <AgNumberInput
                                            v-model="attachment.num"
                                            class="ap-gm-workspace__attachment-quantity"
                                            label="数量"
                                            :min="1"
                                            :max="1_000_000"
                                            :step="1"
                                            :disabled="formDisabled || !attachment.itemId"
                                            :error="quantityError(attachment.num)"
                                        />
                                        <ApButton
                                            v-if="attachment.itemId || attachments.length > 1"
                                            class="ap-gm-workspace__remove-attachment"
                                            variant="ghost"
                                            size="sm"
                                            :disabled="formDisabled"
                                            :aria-label="'移除第 ' + attachment.key + ' 个附件行'"
                                            @click="removeAttachment(attachment.key)"
                                        >
                                            移除
                                        </ApButton>
                                    </div>
                                    <ApGmItemCatalog
                                        v-model:query="catalogQuery"
                                        v-model:category="catalogCategory"
                                        v-model:page="catalogPage"
                                        :items="props.items"
                                        :selected-ids="selectedItemIds"
                                        :disabled="formDisabled"
                                        @select="selectAttachment"
                                    />
                                    <p class="ap-gm-workspace__catalog-note">
                                        未开封礼包可作为附件入库；使用或开箱以已支持的游戏功能为准。
                                    </p>
                                </div>
                                <ApEmptyState
                                    v-else
                                    title="物品目录暂不可用"
                                    description="物品选项将在目录载入后显示。"
                                />
                            </ApCard>

                            <div class="ap-gm-workspace__submit-row">
                                <div class="ap-gm-workspace__submit-hint">
                                    <ApIcon name="archive" :size="17" />
                                    <span>
                                        {{ props.ready ? '发送至当前本地存档' : '等待本地存档就绪后发送' }}
                                    </span>
                                </div>
                                <ApButton
                                    class="ap-gm-workspace__submit-button"
                                    :busy="props.busy"
                                    :disabled="!canSubmitMail"
                                    aria-label="发送邮件到当前本地存档"
                                    @click="submitMail"
                                >
                                    发送邮件
                                </ApButton>
                            </div>
                        </section>

                        <section v-else-if="activeId === 'message'" class="ap-gm-workspace__tab-panel">
                            <div class="ap-gm-workspace__section-heading">
                                <div>
                                    <p class="ap-gm-workspace__eyebrow ag-mono">CHARACTER DISPATCH</p>
                                    <h2>修正者消息</h2>
                                </div>
                                <span class="ap-gm-workspace__section-note">选择消息发信者</span>
                            </div>

                            <ApCard
                                class="ap-gm-workspace__form-card"
                                index="03"
                                title="消息内容"
                                description="以选定修正者身份，向当前本地管理员发送消息。"
                            >
                                <div class="ap-gm-workspace__form-stack">
                                    <AgSelect
                                        v-model="characterId"
                                        :options="characterOptions"
                                        label="发信修正者"
                                        :disabled="formDisabled || !props.characters.length"
                                        required
                                    />
                                    <p v-if="!props.characters.length" class="ap-gm-workspace__field-help">
                                        修正者目录暂不可用。
                                    </p>
                                    <AgTextarea
                                        v-model="messageBody"
                                        label="消息正文"
                                        placeholder="输入修正者消息"
                                        :rows="8"
                                        :max-chars="1000"
                                        :max-bytes="4000"
                                        required
                                        :disabled="formDisabled"
                                        :error="messageBodyError"
                                    />
                                </div>
                            </ApCard>

                            <div class="ap-gm-workspace__submit-row">
                                <div class="ap-gm-workspace__submit-hint">
                                    <ApIcon name="archive" :size="17" />
                                    <span>
                                        {{ props.ready ? '发送至当前本地存档' : '等待本地存档就绪后发送' }}
                                    </span>
                                </div>
                                <ApButton
                                    class="ap-gm-workspace__submit-button"
                                    :busy="props.busy"
                                    :disabled="!canSubmitMessage"
                                    aria-label="以选定修正者身份发送消息到当前本地存档"
                                    @click="submitMessage"
                                >
                                    发送消息
                                </ApButton>
                            </div>
                        </section>

                        <section v-else class="ap-gm-workspace__tab-panel">
                            <div class="ap-gm-workspace__section-heading">
                                <div>
                                    <p class="ap-gm-workspace__eyebrow ag-mono">LOCAL SEND HISTORY</p>
                                    <h2>发送记录</h2>
                                </div>
                            </div>

                            <div v-if="props.history.length" class="ap-gm-workspace__history-wrap">
                                <table class="ap-gm-workspace__history-table">
                                    <caption class="ag-sr-only">GM 发送记录</caption>
                                    <thead>
                                        <tr>
                                            <th scope="col">类型</th>
                                            <th scope="col">摘要</th>
                                            <th scope="col">时间</th>
                                            <th scope="col">结果</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        <tr v-for="entry in props.history" :key="entry.id">
                                            <td data-label="类型">
                                                <ApBadge size="sm" :tone="entry.kind === 'mail' ? 'telemetry' : 'neutral'">
                                                    {{ historyKindLabel(entry) }}
                                                </ApBadge>
                                            </td>
                                            <td class="ap-gm-workspace__history-summary" data-label="摘要">
                                                {{ entry.title }}
                                            </td>
                                            <td data-label="时间">
                                                <time class="ag-mono" :datetime="new Date(entry.createdAt).toISOString()">
                                                    {{ historyTime(entry.createdAt) }}
                                                </time>
                                            </td>
                                            <td data-label="结果">
                                                <ApBadge size="sm" :tone="entry.delivery === 'saved' ? 'success' : 'danger'">
                                                    {{ historyResultLabel(entry.delivery) }}
                                                </ApBadge>
                                            </td>
                                        </tr>
                                    </tbody>
                                </table>
                            </div>
                            <ApEmptyState
                                v-else
                                title="还没有发送记录"
                                description="提交邮件或修正者消息后，记录会显示在这里。"
                            />
                        </section>
                    </template>
                </ApTabs>
            </main>

            <aside class="ap-gm-workspace__preview" aria-label="即时预览与发送目标">
                <ApCard index="PREVIEW" :title="activeTab === 'history' ? '最近发送' : '即时预览'" surface="elevated">
                    <article v-if="activeTab === 'mail'" class="ap-gm-workspace__mail-preview">
                        <div class="ap-gm-workspace__preview-paperline ag-mono">
                            <span>SYSTEM MAIL</span>
                            <span>LOCAL ARCHIVE</span>
                        </div>
                        <p class="ap-gm-workspace__mail-kicker">来自 {{ mailSender.trim() || '发件人' }}</p>
                        <h3>{{ mailTitle.trim() || '邮件标题' }}</h3>
                        <div class="ap-gm-workspace__mail-body">
                            {{ mailBody.trim() || '邮件正文会在此处即时呈现。' }}
                        </div>
                        <div class="ap-gm-workspace__mail-meta">
                            <span>有效期</span>
                            <strong class="ag-mono">{{ expiryDays ?? '—' }} 天</strong>
                        </div>
                        <div v-if="mailAttachmentPreview.length" class="ap-gm-workspace__mail-attachments">
                            <span>附件</span>
                            <div class="ap-gm-workspace__attachment-chips">
                                <ApBadge
                                    v-for="attachment in mailAttachmentPreview"
                                    :key="attachment.id"
                                    size="sm"
                                    tone="telemetry"
                                >
                                    {{ attachment.name }} × {{ attachment.num ?? '—' }}
                                </ApBadge>
                            </div>
                        </div>
                    </article>

                    <article v-else-if="activeTab === 'message'" class="ap-gm-workspace__message-preview">
                        <div class="ap-gm-workspace__message-head">
                            <div class="ap-gm-workspace__message-avatar ag-mono" aria-hidden="true">
                                {{ selectedCharacter?.name.slice(0, 1) ?? '修' }}
                            </div>
                            <div>
                                <p class="ap-gm-workspace__message-recipient">
                                    发信人 <strong>{{ selectedCharacter?.name ?? '尚未选择修正者' }}</strong>
                                </p>
                                <span class="ap-gm-workspace__message-caption ag-mono">发送给当前本地管理员 · 本地存档</span>
                            </div>
                        </div>
                        <div class="ap-gm-workspace__message-bubble">
                            {{ messageBody.trim() || '消息正文会在此处即时呈现。' }}
                        </div>
                    </article>

                    <article v-else class="ap-gm-workspace__recent-preview">
                        <template v-if="props.history.length">
                            <div
                                v-for="entry in props.history.slice(0, 3)"
                                :key="entry.id"
                                class="ap-gm-workspace__recent-entry"
                            >
                                <span class="ap-gm-workspace__recent-marker" aria-hidden="true" />
                                <div class="ap-gm-workspace__recent-copy">
                                    <div class="ap-gm-workspace__recent-title">
                                        <strong>{{ historyKindLabel(entry) }}</strong>
                                        <span class="ag-mono">{{ historyTime(entry.createdAt) }}</span>
                                    </div>
                                    <p>{{ entry.title }}</p>
                                    <small>{{ historyResultLabel(entry.delivery) }}</small>
                                </div>
                            </div>
                        </template>
                        <ApEmptyState
                            v-else
                            title="尚无发送记录"
                            description="最近的记录会显示在这里。"
                        />
                    </article>
                </ApCard>
            </aside>
        </div>
    </div>
</template>

<style scoped>
.ap-gm-workspace {
    min-height: 100dvh;
    min-width: 0;
    background-color: var(--ag-bg-canvas);
    color: var(--ag-ink-primary);
}

.ap-gm-workspace--embedded {
    min-height: auto;
    background: transparent;
}

.ap-gm-workspace__masthead {
    position: sticky;
    top: 0;
    z-index: var(--ag-z-nav);
    border-bottom: 1px solid var(--ag-border);
    background: var(--ag-bg-glass);
    backdrop-filter: blur(14px);
}

.ap-gm-workspace--embedded .ap-gm-workspace__masthead {
    display: none;
}

.ap-gm-workspace__masthead-inner {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px 16px;
    max-width: var(--ag-content-max);
    margin: 0 auto;
    padding: 10px var(--ag-space-5);
}

.ap-gm-workspace__brand {
    display: flex;
    align-items: center;
    gap: 10px;
}

.ap-gm-workspace__brand-copy {
    display: grid;
    line-height: 1.1;
}

.ap-gm-workspace__wordmark {
    font-family: var(--ag-font-editorial);
    font-size: 1rem;
    font-weight: 700;
    letter-spacing: 0.06em;
}

.ap-gm-workspace__brand-copy small {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.ap-gm-workspace__masthead-meta {
    display: flex;
    align-items: center;
    gap: 10px;
}

.ap-gm-workspace__edition {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.08em;
}

.ap-gm-workspace__body {
    display: grid;
    min-width: 0;
    max-width: var(--ag-content-max);
    margin: 0 auto;
    padding: var(--ag-space-5);
    grid-template-columns: minmax(0, 1.48fr) minmax(260px, 0.92fr);
    gap: var(--ag-space-5);
    align-items: start;
}

.ap-gm-workspace--embedded .ap-gm-workspace__body {
    max-width: none;
    padding: 0;
}

.ap-gm-workspace__editor {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-4);
}

.ap-gm-workspace__intro {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: 12px 18px;
    padding-bottom: var(--ag-space-4);
    border-bottom: 1px solid var(--ag-border);
}

.ap-gm-workspace__eyebrow {
    margin: 0 0 4px;
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.ap-gm-workspace__intro h1 {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: var(--ag-text-h1);
    font-weight: 600;
}

.ap-gm-workspace__intro p {
    margin: 4px 0 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-sm);
}

.ap-gm-workspace__intro-right {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 14px;
}

.ap-gm-workspace__revision {
    display: grid;
    text-align: right;
}

.ap-gm-workspace__revision span {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.ap-gm-workspace__revision strong {
    font-size: var(--ag-text-sm);
    color: var(--ag-telemetry);
}

.ap-gm-workspace__tab-panel {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-4);
}

.ap-gm-workspace__section-heading {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: 8px 16px;
}

.ap-gm-workspace__section-heading h2 {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: 1.25rem;
    font-weight: 600;
}

.ap-gm-workspace__section-note {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.ap-gm-workspace__form-stack {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-4);
}

.ap-gm-workspace__form-row {
    display: grid;
    min-width: 0;
    grid-template-columns: minmax(0, 1.25fr) minmax(170px, 0.9fr);
    gap: var(--ag-space-3);
    align-items: start;
}

.ap-gm-workspace__attachment-list {
    display: grid;
    min-width: 0;
    gap: 12px;
}

.ap-gm-workspace__attachment-row {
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

.ap-gm-workspace__attachment-item {
    display: grid;
    min-width: 140px;
    flex: 1 1 180px;
    gap: 3px;
}

.ap-gm-workspace__attachment-item strong {
    font-size: var(--ag-text-sm);
    color: var(--ag-ink-primary);
    overflow-wrap: anywhere;
}

.ap-gm-workspace__attachment-item small {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.ap-gm-workspace__attachment-quantity {
    flex: 0 0 180px;
    min-width: 150px;
}

.ap-gm-workspace__catalog-note,
.ap-gm-workspace__field-help {
    margin: 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    line-height: 1.5;
}

.ap-gm-workspace__submit-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding-top: var(--ag-space-2);
}

.ap-gm-workspace__submit-hint {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-gm-workspace__history-wrap {
    overflow-x: auto;
    min-width: 0;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-surface);
}

.ap-gm-workspace__history-table {
    width: 100%;
    border-collapse: collapse;
    font-size: var(--ag-text-sm);
}

.ap-gm-workspace__history-table th,
.ap-gm-workspace__history-table td {
    padding: 10px 12px;
    border-bottom: 1px solid var(--ag-border);
    text-align: left;
    vertical-align: middle;
}

.ap-gm-workspace__history-table th {
    background: var(--ag-bg-recessed);
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    font-weight: 600;
    white-space: nowrap;
}

.ap-gm-workspace__history-table tbody tr:last-child td {
    border-bottom: 0;
}

.ap-gm-workspace__history-summary {
    min-width: 185px;
    overflow-wrap: anywhere;
}

.ap-gm-workspace__preview {
    position: sticky;
    top: 86px;
    min-width: 0;
}

.ap-gm-workspace--embedded .ap-gm-workspace__preview {
    top: 120px;
}

.ap-gm-workspace__mail-preview,
.ap-gm-workspace__message-preview,
.ap-gm-workspace__recent-preview {
    display: grid;
    gap: 12px;
}

.ap-gm-workspace__preview-paperline {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    padding-bottom: 8px;
    border-bottom: 1px solid var(--ag-border);
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.08em;
}

.ap-gm-workspace__mail-kicker {
    margin: 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-gm-workspace__mail-preview h3 {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: 1.15rem;
    overflow-wrap: anywhere;
}

.ap-gm-workspace__mail-body,
.ap-gm-workspace__message-bubble {
    padding: 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-recessed);
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-sm);
    line-height: 1.65;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
}

.ap-gm-workspace__mail-meta {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    padding-block: 6px;
    border-top: 1px solid var(--ag-border);
    font-size: var(--ag-text-xs);
    color: var(--ag-ink-muted);
}

.ap-gm-workspace__mail-attachments {
    display: grid;
    gap: 6px;
    font-size: var(--ag-text-xs);
    color: var(--ag-ink-muted);
}

.ap-gm-workspace__attachment-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
}

.ap-gm-workspace__message-head {
    display: flex;
    align-items: center;
    gap: 12px;
}

.ap-gm-workspace__message-avatar {
    display: grid;
    width: 38px;
    height: 38px;
    flex: 0 0 auto;
    place-items: center;
    border: 1px solid var(--ag-border-strong);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-recessed);
    color: var(--ag-accent);
    font-weight: 700;
}

.ap-gm-workspace__message-recipient {
    margin: 0;
    font-size: var(--ag-text-sm);
}

.ap-gm-workspace__message-caption {
    display: block;
    margin-top: 2px;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.ap-gm-workspace__recent-entry {
    display: grid;
    grid-template-columns: 8px minmax(0, 1fr);
    gap: 10px;
    padding-bottom: 10px;
    border-bottom: 1px solid var(--ag-border);
}

.ap-gm-workspace__recent-entry:last-child {
    padding-bottom: 0;
    border-bottom: 0;
}

.ap-gm-workspace__recent-marker {
    width: 7px;
    height: 7px;
    margin-top: 6px;
    border-radius: 50%;
    background: var(--ag-telemetry);
}

.ap-gm-workspace__recent-title {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    font-size: var(--ag-text-xs);
}

.ap-gm-workspace__recent-title span {
    color: var(--ag-ink-muted);
}

.ap-gm-workspace__recent-copy p {
    margin: 4px 0 2px;
    font-size: var(--ag-text-sm);
    overflow-wrap: anywhere;
}

.ap-gm-workspace__recent-copy small {
    color: var(--ag-success);
    font-size: var(--ag-text-micro);
}

@media (max-width: 1040px) {
    .ap-gm-workspace__body {
        grid-template-columns: minmax(0, 1fr);
    }

    .ap-gm-workspace__preview {
        position: static;
    }
}

@media (max-width: 640px) {
    .ap-gm-workspace__body {
        padding: var(--ag-space-4);
    }

    .ap-gm-workspace--embedded .ap-gm-workspace__body {
        padding: 0;
    }

    .ap-gm-workspace__form-row {
        grid-template-columns: minmax(0, 1fr);
    }

    .ap-gm-workspace__attachment-quantity {
        flex: 1 1 100%;
    }
}
</style>
