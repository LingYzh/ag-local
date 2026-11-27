export interface SaveBackupInspection {
    name: string;
    nickname: string;
    level: number;
    createdLabel: string;
    fileLabel: string;
    verified: boolean;
}

export interface SaveBackupResult {
    inspection: SaveBackupInspection | null;
    exportedFileLabel: string | null;
    restoredSaveId: string | null;
}
