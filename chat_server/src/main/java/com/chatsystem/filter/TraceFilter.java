package com.chatsystem.filter;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.UUID;

/**
 * 全链路追踪过滤器 —— 为每个 HTTP 请求生成/提取 traceId，写入 MDC 和响应头。
 *
 * <p>traceId 贯穿 chat_server → chat_agent → chat_bot_agent 全链路，
 * 通过 HTTP 请求头 X-Trace-Id 传递。
 *
 * <p>优先级：请求头已有 X-Trace-Id → 复用；无 → 生成新 UUID。
 */
@Component
public class TraceFilter extends OncePerRequestFilter {

    private static final Logger log = LoggerFactory.getLogger(TraceFilter.class);

    /** HTTP 请求头：全链路追踪 ID */
    public static final String TRACE_ID_HEADER = "X-Trace-Id";

    /** MDC 中存储 traceId 的 key */
    public static final String MDC_TRACE_ID_KEY = "traceId";

    @Override
    protected void doFilterInternal(HttpServletRequest request,
                                    HttpServletResponse response,
                                    FilterChain filterChain)
            throws ServletException, IOException {

        // 1. 从请求头提取 traceId，没有则生成新 UUID
        String traceId = request.getHeader(TRACE_ID_HEADER);
        if (traceId == null || traceId.isEmpty()) {
            traceId = UUID.randomUUID().toString().substring(0, 8);
        }

        // 2. 写入 MDC，后续所有日志自动带上 [traceId]
        MDC.put(MDC_TRACE_ID_KEY, traceId);

        // 3. 响应头返回 traceId，方便前端/调用方追踪
        response.setHeader(TRACE_ID_HEADER, traceId);

        try {
            log.debug("请求进入: {} {}, traceId={}", request.getMethod(), request.getRequestURI(), traceId);
            filterChain.doFilter(request, response);
        } finally {
            // 4. 请求结束后清理 MDC，防止线程池复用时串数据
            MDC.remove(MDC_TRACE_ID_KEY);
        }
    }
}
