import { expect, test } from 'vitest'
import { ownName } from './server'

// The same cases as in the server's test_providers.py.
test.each([
  ['deepseek', 'deepseek-flash', 'Argus Flash'],
  ['deepseek', 'deepseek-v4-pro', 'Argus Pro'],
  ['ollama', 'qwen3:4b-instruct', 'Argus Local 4B Instruct'],
  ['ollama', 'qwen3-coder:30b', 'Argus Local Coder 30B'],
])('a model of %s that is not in the list: %s', (provider, model, name) => expect(ownName(provider, model)).toBe(name))
