package com.chatsystem.model;

import com.fasterxml.jackson.annotation.JsonProperty;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * JSON-RPC 2.0 请求体模型
 *
 * <p>用途：封装向 chat_agent 发起的 JSON-RPC 调用请求，包含协议版本、方法名、
 * 参数以及请求 ID。该对象会被 Jackson 序列化为标准的 JSON-RPC 2.0 格式。
 *
 * <p>格式示例：
 * <pre>{@code
 * {
 *   "jsonrpc": "2.0",
 *   "method": "group_chat",
 *   "params": { ...ContextBuilder 输出的上下文... },
 *   "id": "req_xxx"
 * }
 * }</pre>
 *
 * @author chat_server
 * @see com.chatsystem.service.AgentRpcClient
 */
@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class RpcRequest {

    /**
     * JSON-RPC 协议版本，固定为 "2.0"
     */
    @JsonProperty("jsonrpc")
    @Builder.Default
    private String jsonrpc = "2.0";

    /**
     * 调用的 RPC 方法名，例如 "group_chat"
     */
    @JsonProperty("method")
    private String method;

    /**
     * RPC 方法的参数，通常传入 ContextBuilder 组装好的上下文字典
     */
    @JsonProperty("params")
    private Object params;

    /**
     * 请求唯一标识，用于请求-响应对齐，格式如 "req_<timestamp>_<random>"
     */
    @JsonProperty("id")
    private String id;
}
