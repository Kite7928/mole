/** @type {import('next').NextConfig} */
const backendInternalUrl = process.env.BACKEND_INTERNAL_URL || 'http://localhost:8000'

const nextConfig = {
  reactStrictMode: true,
  swcMinify: true,
  // 关闭 Next 对尾斜杠的 308 跳转，避免 /backend-api/api/* 代理路径被改写后
  // 在不自动跟随 308 的客户端（脚本/部分库）上失败。
  skipTrailingSlashRedirect: true,
  // AI 标题/正文可能 30–120s；默认代理超时过短会出现前端 500 + socket hang up，
  // 而后端日志仍显示 200。
  experimental: {
    proxyTimeout: 300000,
  },
  images: {
    domains: ['localhost', 'image.pollinations.ai', 'img.ithome.com'],
    remotePatterns: [
      {
        protocol: 'https',
        hostname: '**',
      },
    ],
  },
  env: {
    NEXT_PUBLIC_API_URL: '/backend-api',
  },
  async rewrites() {
    return [
      {
        source: '/backend-api/api/:resource',
        destination: `${backendInternalUrl}/api/:resource/`,
      },
      {
        source: '/backend-api/:path*',
        destination: `${backendInternalUrl}/:path*`,
      },
      {
        source: '/uploads/:path*',
        destination: `${backendInternalUrl}/uploads/:path*`,
      },
    ]
  },
}

module.exports = nextConfig