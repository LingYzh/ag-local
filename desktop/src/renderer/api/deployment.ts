import type { DeploymentRequest, DeploymentSetupStatus } from '../../shared/deployment-contracts';
import type { DesktopBridge, Result } from '../../shared/contracts';
import { normalizeDeploymentRequest } from '../../shared/deployment-contracts';

type DeploymentMethod =
    | 'getDeploymentSetup'
    | 'chooseDeploymentClient'
    | 'saveDeploymentClient'
    | 'cancelDeploymentClient'
    | 'refreshDeploymentMetadata'
    | 'chooseDeploymentData'
    | 'addExistingSave';

function getBridge(): DesktopBridge {
    const bridge = window.apDesktop;
    if (!bridge) {
        throw { code: 'DESKTOP_UNAVAILABLE', detail: '请通过 Electron 启动桌面底座。' };
    }
    return bridge;
}

async function callDeployment<T>(request: (bridge: DesktopBridge) => Promise<Result<T>>): Promise<T> {
    const result = await request(getBridge());
    if (!result.ok) {
        throw result.error;
    }
    return result.value;
}

function callStatusMethod(method: DeploymentMethod): Promise<DeploymentSetupStatus> {
    return callDeployment((bridge) => bridge[method]());
}

export function getDeploymentSetup(): Promise<DeploymentSetupStatus> {
    return callStatusMethod('getDeploymentSetup');
}

export function chooseDeploymentClient(): Promise<DeploymentSetupStatus> {
    return callStatusMethod('chooseDeploymentClient');
}

export function saveDeploymentClient(): Promise<DeploymentSetupStatus> { return callStatusMethod('saveDeploymentClient'); }
export function cancelDeploymentClient(): Promise<DeploymentSetupStatus> { return callStatusMethod('cancelDeploymentClient'); }
export function refreshDeploymentMetadata(): Promise<DeploymentSetupStatus> { return callStatusMethod('refreshDeploymentMetadata'); }

export function chooseDeploymentData(): Promise<DeploymentSetupStatus> {
    return callStatusMethod('chooseDeploymentData');
}

export function addExistingSave(): Promise<DeploymentSetupStatus> {
    return callStatusMethod('addExistingSave');
}

export function prepareDeployment(request: DeploymentRequest): Promise<DeploymentSetupStatus> {
    const normalized = normalizeDeploymentRequest(request);
    return callDeployment((bridge) => bridge.prepareDeployment(normalized));
}
