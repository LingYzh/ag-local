export interface GmCatalogItem {
    id: string
    name: string
    category: string
    categoryName: string
}

export interface GmCharacterOption {
    id: string
    name: string
}

export interface GmHistoryEntry {
    id: string
    kind: 'mail' | 'message'
    title: string
    createdAt: number
    delivery: 'saved'
}

export interface GmMailAttachment {
    id: string
    num: number
}

export type GmSubmitPayload =
    | {
        kind: 'mail'
        title: string
        sender: string
        body: string
        expiryDays: number
        attachments: GmMailAttachment[]
    }
    | {
        kind: 'message'
        characterId: string
        body: string
    }

export type GmWorkspaceTab = 'mail' | 'message' | 'history'
