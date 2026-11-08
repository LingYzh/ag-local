import { isDeploymentSaveName } from '@shared/deployment-contracts';
import { gmErrorDetail, isPositiveSafeInteger } from '@shared/gm-contracts';
import {
    REQUEST_LOG_CACHE_LIMIT,
    REQUEST_LOG_PAGE_LIMIT,
    REQUEST_LOG_SLOW_MS,
} from '@shared/request-log-contracts';

export {
    REQUEST_LOG_CACHE_LIMIT,
    REQUEST_LOG_PAGE_LIMIT,
    REQUEST_LOG_SLOW_MS,
    gmErrorDetail,
    isDeploymentSaveName,
    isPositiveSafeInteger,
};

/**
 * Shared client-side field validation aligned with desktop/src/shared/deployment-contracts.ts.
 * @param {string} value
 * @returns {string | undefined}
 */
export function validateSaveName(value) {
    const trimmed = String(value ?? '').trim();
    if ([...trimmed].length < 1 || [...trimmed].length > 60) {
        return '请输入 1 到 60 个字符的存档名称。';
    }
    if (!isDeploymentSaveName(trimmed)) {
        return '名称支持文字、数字、符号和半角空格；请替换全角空格或不可见字符。';
    }
    return undefined;
}

/**
 * Validate UTF-8 character and byte limits for GM text inputs.
 * @param {string} value
 * @param {{ maxChars: number, maxBytes?: number, label: string, allowEmpty?: boolean }} opts
 * @returns {string | undefined}
 */
export function validateGmText(value, opts) {
    const raw = String(value ?? '');
    if (raw.length === 0) {
        return opts.allowEmpty ? undefined : undefined;
    }
    if (raw.trim().length === 0) {
        return `${opts.label}不能只包含空格。`;
    }
    if ([...raw].length > opts.maxChars) {
        return `${opts.label}不能超过 ${opts.maxChars} 个字符。`;
    }
    if (opts.maxBytes && new TextEncoder().encode(raw).length > opts.maxBytes) {
        return `${opts.label}UTF-8 字节长度不能超过 ${opts.maxBytes} 字节。`;
    }
    return undefined;
}

/**
 * Validate strict integer range for GM expiry days or item quantities.
 * @param {number | null | undefined} value
 * @param {{ min: number, max: number, label: string }} opts
 * @returns {string | undefined}
 */
export function validateGmInteger(value, opts) {
    if (typeof value !== 'number' || !Number.isInteger(value) || value < opts.min || value > opts.max) {
        return `${opts.label}须为 ${opts.min.toLocaleString('zh-CN')} 到 ${opts.max.toLocaleString('zh-CN')} 的整数。`;
    }
    return undefined;
}
