import { api } from '../api/client'
import { resource } from './resource'

/** Copies of everything that the assistant keeps. */
export const backups = resource(api.backups)
