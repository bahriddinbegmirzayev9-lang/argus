/** The product's working name lives here and nowhere else in the code. */
export const PRODUCT = { name: 'Zehn', version: '0.2.0' } as const

/** Commands for the project folder, as shown to the user. */
export const START = 'uv run --project server zehn'
export const ADD_KEY = `${START} --key`
export const FORGET_PASSPHRASE = `${START} --forget-passphrase`
