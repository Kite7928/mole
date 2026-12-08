import type { AdminSession } from './api'
import { apiFetch, getAdminSession, loginAdmin, logoutAdmin } from './api'

const requestContract: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response> = apiFetch
const loginContract: (username: string, password: string) => Promise<AdminSession> = loginAdmin
const sessionContract: () => Promise<AdminSession> = getAdminSession
const logoutContract: () => Promise<void> = logoutAdmin

void requestContract
void loginContract
void sessionContract
void logoutContract
