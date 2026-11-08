import { spawnSync } from 'node:child_process';
import { isAbsolute, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export function buildDesktopLauncher() {
    if (process.platform !== 'win32') {
        throw new Error('The native desktop launcher must be built on Windows.');
    }
    const systemRoot = process.env.SystemRoot ?? 'C:\\Windows';
    if (!isAbsolute(systemRoot)) throw new Error('Windows system directory must be absolute.');
    const repository = fileURLToPath(new URL('../../', import.meta.url));
    const result = spawnSync(join(systemRoot, 'System32/WindowsPowerShell/v1.0/powershell.exe'), [
        '-NoProfile', '-EP', 'Bypass', '-File',
        join(repository, 'tools/lab/build-desktop-launcher.ps1')
    ], { cwd: repository, stdio: 'inherit', windowsHide: true });
    if (result.error) throw result.error;
    if (result.status !== 0) throw new Error(`Native launcher build failed (${result.status ?? 'no exit code'}).`);
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
    buildDesktopLauncher();
}
