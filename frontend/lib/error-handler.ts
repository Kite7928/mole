/**
 * 错误处理工具
 * 统一处理API调用错误和用户提示
 */

export interface APIError {
  status: number
  message: string
  detail?: string
  type?: string
}

/**
 * 处理API响应错误
 */
export async function handleAPIResponse<T>(
  response: Response,
  errorMessage: string = '请求失败'
): Promise<T> {
  if (!response.ok) {
    const status = response.status
    let errorDetail = errorMessage

    try {
      const errorData = await response.json()
      errorDetail = errorData.detail || errorData.message || errorDetail
    } catch (e) {
      // 如果无法解析JSON，使用默认错误消息
      errorDetail = `${errorMessage} (状态码: ${status})`
    }

    const error: APIError = {
      status,
      message: errorMessage,
      detail: errorDetail
    }

    throw error
  }

  return response.json() as Promise<T>
}

/**
 * 格式化错误消息以便显示给用户
 */
export function formatErrorMessage(error: unknown): string {
  if (error instanceof Error) {
    return error.message
  }

  if (typeof error === 'string') {
    return error
  }

  if (error && typeof error === 'object' && 'detail' in error) {
    return String(error.detail)
  }

  return '发生未知错误，请稍后重试'
}

/**
 * 检查是否为网络错误
 */
export function isNetworkError(error: unknown): boolean {
  if (error instanceof TypeError) {
    // TypeError 通常表示网络错误（如 fetch 失败）
    return error.message.includes('fetch') || 
           error.message.includes('Network') ||
           error.message.includes('Failed to fetch')
  }
  return false
}

/**
 * 检查是否为超时错误
 */
export function isTimeoutError(error: unknown): boolean {
  if (error instanceof Error) {
    return error.message.includes('timeout') || 
           error.message.includes('超时')
  }
  return false
}

/**
 * 检查是否为认证错误
 */
export function isAuthError(error: unknown): boolean {
  if (typeof error === 'object' && error !== null) {
    const apiError = error as APIError
    return apiError.status === 401 || apiError.status === 403
  }
  return false
}

/**
 * 检查是否为服务器错误
 */
export function isServerError(error: unknown): boolean {
  if (typeof error === 'object' && error !== null) {
    const apiError = error as APIError
    return apiError.status >= 500
  }
  return false
}

/**
 * 获取友好的错误提示
 */
export function getFriendlyErrorMessage(error: unknown): string {
  if (isNetworkError(error)) {
    return '网络连接失败，请检查网络设置'
  }

  if (isTimeoutError(error)) {
    return '请求超时，请稍后重试'
  }

  if (isAuthError(error)) {
    return '权限不足，请重新登录'
  }

  if (isServerError(error)) {
    return '服务器暂时不可用，请稍后重试'
  }

  return formatErrorMessage(error)
}

/**
 * 显示错误提示（使用浏览器的 alert，后续可以替换为 toast）
 */
export function showErrorToast(message: string) {
  // 这里可以使用任何 toast 库，如 react-hot-toast
  console.error('错误:', message)
  alert(message) // 临时使用 alert，后续替换为 toast 组件
}

/**
 * 显示成功提示
 */
export function showSuccessToast(message: string) {
  console.log('成功:', message)
  alert(message) // 临时使用 alert，后续替换为 toast 组件
}

/**
 * 显示警告提示
 */
export function showWarningToast(message: string) {
  console.warn('警告:', message)
  alert(message) // 临时使用 alert，后续替换为 toast 组件
}

/**
 * 统一的 API 错误处理函数
 */
export async function fetchWithErrorHandling<T>(
  url: string,
  options?: RequestInit,
  errorMessage?: string
): Promise<T> {
  try {
    const response = await fetch(url, options)
    return await handleAPIResponse<T>(response, errorMessage)
  } catch (error) {
    const friendlyMessage = getFriendlyErrorMessage(error)
    showErrorToast(friendlyMessage)
    throw error
  }
}