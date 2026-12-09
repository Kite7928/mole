import assert from 'node:assert/strict'
import test from 'node:test'
import { shouldRedirectToLogin } from './admin-gate-session-state.ts'

test('does not redirect while a protected route is replacing the prior login route state', () => {
  assert.equal(shouldRedirectToLogin('/', 'anonymous', '/login'), false)
})

test('redirects only after the current protected route has completed as anonymous', () => {
  assert.equal(shouldRedirectToLogin('/', 'anonymous', '/'), true)
})
