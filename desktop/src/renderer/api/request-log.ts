import {
    isRequestLogPage,
    normalizeRequestLogQuery,
    type RequestLogPage,
    type RequestLogQuery,
} from '../../shared/request-log-contracts'

export async function getLocalRequests(query: RequestLogQuery): Promise<RequestLogPage> {
    const bridge = window.apDesktop
    if (!bridge) throw { code: 'DESKTOP_UNAVAILABLE', detail: '请通过 Electron 查看本地请求流水。' }
    const normalizedQuery = normalizeRequestLogQuery(query)
    const result = await bridge.getLocalRequests(normalizedQuery)
    if (!result.ok) throw result.error
    if (!isRequestLogPage(result.value, normalizedQuery)) {
        throw { code: 'LOCAL_REQUEST_RESPONSE_INVALID', detail: '请求流水响应结构无效。' }
    }
    return result.value
}
