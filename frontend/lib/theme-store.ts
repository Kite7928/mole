import { create } from 'zustand'

type Theme = 'light' | 'dark'

interface ThemeStore {
  theme: Theme
  setTheme: (theme: Theme) => void
  toggleTheme: () => void
}

export const useThemeStore = create<ThemeStore>((set) => ({
  theme: 'dark',
  setTheme: (theme) => {
    set({ theme })
    // 保存到 localStorage
    if (typeof window !== 'undefined') {
      localStorage.setItem('theme', theme)
      document.documentElement.classList.remove('light', 'dark')
      document.documentElement.classList.add(theme)
      // 移除亮度滤镜
      document.documentElement.style.filter = ''
    }
  },
  toggleTheme: () => {
    set((state) => {
      const newTheme = state.theme === 'dark' ? 'light' : 'dark'
      if (typeof window !== 'undefined') {
        localStorage.setItem('theme', newTheme)
        document.documentElement.classList.remove('light', 'dark')
        document.documentElement.classList.add(newTheme)
        // 移除亮度滤镜
        document.documentElement.style.filter = ''
      }
      return { theme: newTheme }
    })
  },
}))

// 初始化主题 - 在客户端挂载时执行
export function initTheme() {
  if (typeof window === 'undefined') return
  
  const savedTheme = localStorage.getItem('theme') as Theme | null
  const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches
  const initialTheme = savedTheme || (prefersDark ? 'dark' : 'light')
  
  document.documentElement.classList.remove('light', 'dark')
  document.documentElement.classList.add(initialTheme)
  
  useThemeStore.setState({ theme: initialTheme })
}