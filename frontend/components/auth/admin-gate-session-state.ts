export type AdminGateAuthStatus = 'loading' | 'authenticated' | 'anonymous'

/** 无需管理员登录即可访问的公开路径（演示模式等）。 */
const PUBLIC_PATHS = ['/demo', '/demo/']

function isPublicPath(pathname: string): boolean {
  return PUBLIC_PATHS.some((p) => pathname === p || pathname.startsWith(`${p}`))
}

export function shouldRedirectToLogin(
  pathname: string,
  status: AdminGateAuthStatus,
  checkedPath: string | null,
): boolean {
  return (
    pathname !== '/login' &&
    !isPublicPath(pathname) &&
    status === 'anonymous' &&
    checkedPath === pathname
  )
}
