import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import path from 'path'
import { fileURLToPath } from 'url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))

/**
 * Vite 配置
 * - 开发环境代理 /api 到 chat_server (localhost:8080)
 * - @framework 指向 vendored Cubism Web Framework
 */
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@framework': path.resolve(__dirname, 'vendor/cubism-framework'),
    },
  },
  server: {
    host: true,
    allowedHosts: true,
    port: 8999,
    proxy: {
      /** 所有 /api 请求转发到 Java 后端 */
      '/api': {
        target: 'http://localhost:8080',
        changeOrigin: true,
      },
    },
  },
})
