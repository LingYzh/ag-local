import { isDeploymentSaveName } from '../../shared/deployment-contracts';

export function saveNameError(value: string): string | undefined {
    const name = value.trim();
    if ([...name].length < 1 || [...name].length > 60) return '请输入 1 到 60 个字符的存档名称。';
    if (!isDeploymentSaveName(value)) return '名称支持文字、数字、符号和半角空格；请替换全角空格或不可见字符。';
    return undefined;
}
