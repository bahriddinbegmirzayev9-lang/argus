import { api } from '../api/client'
import { resource } from './resource'

/** The screen of this computer: which windows there are, and what may be done with them. */
export const desktop = resource(api.desktop)
