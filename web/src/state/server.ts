import { PRODUCT } from '../app/product'
import { create } from 'zustand'
import { api, codeOf, type ErrorCode, type ModelInfo, type ModelOverview } from '../api/client'

/** What is known about the Argus server and the models it can use. */
interface Server {
  /** Null until the first answer. */
  online: boolean | null
  models: ModelOverview | null
}

export const useServer = create<Server>()(() => ({ online: null, models: null }))

const RETRY_MS = 2000
let retry = 0
let asking: Promise<void> | null = null

/** Loads the models. While the server does not answer, keeps trying until it does. */
export function connect(refresh = false): Promise<void> {
  window.clearTimeout(retry)
  asking ??= api
    .models(refresh)
    .then(
      (models) => useServer.setState({ online: true, models }),
      (error: unknown) => {
        if (codeOf(error) === 'offline') noteFailure('offline')
      },
    )
    .finally(() => {
      asking = null
    })
  return asking
}

/** A model that could not be reached may be back. Without this, a weaker one would go on in its place. */
export function lookAgain() {
  if (useServer.getState().models?.providers.some((p) => p.error === 'unreachable')) void connect()
}

/** Failures which mean that the models are not what they were when they were loaded. */
const OUTDATED: readonly ErrorCode[] = ['no_key', 'bad_key', 'no_models', 'model_missing', 'unreachable']

/** Every failed request and answer passes here, so a lost server or model is noticed wherever it shows first. */
export function noteFailure(code: ErrorCode): ErrorCode {
  if (OUTDATED.includes(code)) void connect()
  if (code === 'offline') {
    useServer.setState({ online: false })
    window.clearTimeout(retry)
    retry = window.setTimeout(() => void connect(), RETRY_MS)
  }
  return code
}

export function findModel(models: ModelOverview | null, id: string | null | undefined): ModelInfo | null {
  if (!id) return null
  return models?.providers.flatMap((p) => p.models).find((m) => m.id === id) ?? null
}

/** The model that will answer next: the chosen one, or the server's usual one. */
export const nextModel = (models: ModelOverview | null, chosen: string | null): ModelInfo | null =>
  findModel(models, chosen ?? models?.usual)

/** The name of a model that is not in the list now. The server's `providers/names.py` does the same. */
export function ownName(provider: string, model: string): string {
  if (provider !== 'deepseek' && provider !== 'ollama') return model
  const words = model
    .replace(/^.*\//, '')
    .replace(/:latest$/, '')
    .split(/[-:_\s]+/)
    .slice(1)
    .filter((word) => word && !(provider === 'deepseek' && /^v?[\d.]+$/i.test(word)))
    .map((word) => (/^[\d.]+[bkm]$/i.test(word) ? word.toUpperCase() : word.charAt(0).toUpperCase() + word.slice(1)))
  return [PRODUCT.name, ...(provider === 'ollama' ? ['Local'] : []), ...(words.length > 0 ? words : [model])].join(' ')
}

/** A readable name for a model that a message was written with, even if it is gone by now. */
export function modelName(models: ModelOverview | null, provider: string | null, model: string | null): string {
  if (!model) return ''
  return findModel(models, `${provider}/${model}`)?.label ?? ownName(provider ?? '', model)
}
