import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

/**
 * Vite 配置
 * - 开发环境代理 /api 到 chat_server (localhost:8080)
 * - 生产构建输出到 dist/
 */
export default defineConfig({
  plugins: [vue()],
  server: {
    port: 3000,
    proxy: {
      /** 所有 /api 请求转发到 Java 后端 */
      '/api': {
        target: 'http://localhost:8080',
        changeOrigin: true,
      },
    },
  },
})
