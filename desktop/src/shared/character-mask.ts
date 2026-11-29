/** Bake the viewer's accessory visibility into standard GLB for external editors. */
export function withoutCharacterMask(bytes: Uint8Array<ArrayBuffer>): Uint8Array<ArrayBuffer> {
    const header = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const jsonEnd = 20 + header.getUint32(12, true);
    const gltf = JSON.parse(new TextDecoder().decode(bytes.subarray(20, jsonEnd)));
    for (const node of gltf.nodes) {
        if (node.extras?.studioAccessory !== 'mask') continue;
        delete node.mesh;
        delete node.skin;
        delete node.extras.studioAccessory;
    }
    // Keep node indices, animation channels and every binary chunk intact.
    const json = new TextEncoder().encode(JSON.stringify(gltf));
    const length = Math.ceil(json.length / 4) * 4;
    const result = new Uint8Array(20 + length + bytes.length - jsonEnd);
    result.set(bytes.subarray(0, 20));
    const output = new DataView(result.buffer);
    output.setUint32(8, result.length, true);
    output.setUint32(12, length, true);
    result.set(json, 20);
    result.fill(0x20, 20 + json.length, 20 + length);
    result.set(bytes.subarray(jsonEnd), 20 + length);
    return result;
}
