/**
 * HTTP 客户端封装
 * 基于 axios，统一管理 API 请求的 baseURL、拦截器和错误处理
 */
import axios from 'axios';
import type { ApiResponse } from '../types';

/** 创建 axios 实例，所有 API 请求统一走 /api 前缀，开发时由 Vite 代理转发到 chat_server */
const client = axios.create({
  baseURL: '/api',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
});

/** 请求拦截器：自动附加登录 Token */
client.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('auth_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    console.log(`[API 请求] ${config.method?.toUpperCase()} ${config.url}`);
    return config;
  },
  (error) => {
    console.error('[API 请求错误]', error);
    return Promise.reject(error);
  }
);

/** 响应拦截器：统一处理错误状态码，提取 data 部分 */
client.interceptors.response.use(
  (response) => {
    const data = response.data as ApiResponse<unknown>;
    console.log(`[API 响应] ${response.config.url} ->`, data.code);
    return response;
  },
  (error) => {
    if (error.response) {
      console.error(`[API 错误] ${error.response.status} ${error.config?.url}`, error.response.data);
    } else if (error.request) {
      console.error('[API 错误] 网络请求无响应', error.config?.url);
    }
    return Promise.reject(error);
  }
);

export default client;
