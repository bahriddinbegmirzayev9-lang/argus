/** Asks a throwaway WebGL 2 context for the graphics card. Undefined means no WebGL. */
export function detectGpu(): string | null | undefined {
  try {
    const gl = document.createElement('canvas').getContext('webgl2')
    if (!gl) return undefined
    const info = gl.getExtension('WEBGL_debug_renderer_info')
    const name: unknown = gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER)
    gl.getExtension('WEBGL_lose_context')?.loseContext()
    return typeof name === 'string' && name ? name : null
  } catch {
    return undefined
  }
}

/** Whether the processor draws in the place of a graphics card. */
export const isSoftware = (gpu: string | null | undefined): boolean =>
  /swiftshader|llvmpipe|softpipe|software|basic render/i.test(gpu ?? '')

/** "ANGLE (AMD, AMD Radeon Graphics (radeonsi, ...), OpenGL ...)" becomes "AMD Radeon Graphics". */
export function shortGpuName(raw: string): string {
  const inner = /^ANGLE \((.*)\)$/.exec(raw)?.[1]
  if (!inner) return raw
  const name = inner.split(', ')[1] ?? inner
  return name.replace(/\s*\(.*$/, '').replace(/\/PCIe.*$/, '').trim() || raw
}
