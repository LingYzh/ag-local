import type { GmSendRequest, GmView, GmReceipt } from '../../shared/gm-contracts';
import { normalizeGmSendRequest } from '../../shared/gm-contracts';
import {
    normalizeGmOrderRequest,
    type GmOrderCatalog,
    type GmOrderPurchaseRequest,
    type GmOrderReceipt,
    type GmOrderRequest,
} from '../../shared/gm-order-contracts';

export async function gmView(): Promise<GmView> {
    const bridge = window.apDesktop;
    if (!bridge) throw { code: 'DESKTOP_UNAVAILABLE', detail: '请通过 Electron 启动桌面底座。' };
    const result = await bridge.gmView();
    if (!result.ok) throw result.error;
    return result.value;
}

export async function gmSend(request: GmSendRequest): Promise<GmReceipt> {
    const bridge = window.apDesktop;
    if (!bridge) throw { code: 'DESKTOP_UNAVAILABLE', detail: '请通过 Electron 启动桌面底座。' };
    const result = await bridge.gmSend(normalizeGmSendRequest(request));
    if (!result.ok) throw result.error;
    return result.value;
}

export async function gmOrder(request: GmOrderRequest): Promise<GmOrderCatalog | GmOrderReceipt> {
    const bridge = window.apDesktop;
    if (!bridge) throw { code: 'DESKTOP_UNAVAILABLE', detail: '请通过 Electron 启动桌面底座。' };
    const result = await bridge.gmOrder(normalizeGmOrderRequest(request));
    if (!result.ok) throw result.error;
    return result.value;
}

export async function gmOrderCatalog(): Promise<GmOrderCatalog> {
    const result = await gmOrder({ operation: 'catalog' });
    return result as GmOrderCatalog;
}

export async function gmOrderPurchase(request: Omit<GmOrderPurchaseRequest, 'operation'>): Promise<GmOrderReceipt> {
    const result = await gmOrder({ operation: 'purchase', ...request });
    return result as GmOrderReceipt;
}
