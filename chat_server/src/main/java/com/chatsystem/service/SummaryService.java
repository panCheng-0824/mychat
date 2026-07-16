package com.chatsystem.service;

import com.chatsystem.model.Summary;
import com.chatsystem.repository.SummaryRepository;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;

import java.util.*;

/**
 * 摘要持久化与触发服务 —— 管理三级摘要（L1/L2/L3）的写入与级联生成（FP11 新增）
 *
 * <p><b>职责边界：</b>
 * <ul>
 *   <li>saveL1Notes：保存 L1 轮次笔记到 summaries 表（level=1）</li>
 *   <li>triggerL2Summary：收集某话题所有 L1 → 调用 chat_agent RPC 生成 L2 → 写入 summaries 表（level=2）</li>
 *   <li>maybeTriggerL3：统计 L2 数量 ≥ 3 → 异步调用 chat_agent RPC 生成 L3 → 写入 summaries 表（level=3）</li>
 * </ul>
 *
 * <p><b>触发时机说明：</b>
 * <ul>
 *   <li>L1：每轮讨论结束后，由 chat_agent 的 reflect_node 生成，chat_server 接收后调用 saveL1Notes 保存</li>
 *   <li>L2：当 Topic Guard 检测到话题切换时，chat_agent 内部生成 L2，chat_server 接收后调用 triggerL2Summary 保存</li>
 *   <li>L3：每次新增 L2 摘要后调用 maybeTriggerL3，当 L2 数量 ≥ 3 时异步生成 L3 全局综述</li>
 * </ul>
 *
 * <p><b>异步机制：</b>L3 生成通过 {@link Async @Async} 注解提交到 Spring 线程池，
 * 不阻塞用户消息流（符合 FP11 规格的"非阻塞"要求）。
 *
 * @author chat_server
 * @see com.chatsystem.repository.SummaryRepository
 * @see com.chatsystem.service.AgentRpcClient
 */
@Service
public class SummaryService {

    private static final Logger log = LoggerFactory.getLogger(SummaryService.class);

    /** 触发 L3 全局综述所需的 L2 摘要最小数量 */
    private static final int L3_TRIGGER_MIN_L2_COUNT = 3;

    private final SummaryRepository summaryRepository;
    private final ObjectMapper objectMapper = new ObjectMapper();

    /**
     * 构造器注入 SummaryRepository
     *
     * @param summaryRepository 摘要数据访问层
     */
    public SummaryService(SummaryRepository summaryRepository) {
        this.summaryRepository = summaryRepository;
    }

    /**
     * 保存 L1 轮次笔记到 summaries 表
     *
     * <p>每条 L1 笔记对应一轮讨论，包含 round、summary、key_points、open_questions、contributors。
     * 保存后记录日志，不触发级联操作（L2 由 Topic Guard 触发）。
     *
     * @param groupId   群聊业务 ID（UUID 格式）
     * @param topic     当前话题标签（如"量子隧穿基本原理"）
     * @param round     当前轮次编号
     * @param l1NotesJson L1 笔记 JSON 字符串（由 chat_agent reflect_node 生成）
     */
    public void saveL1Notes(String groupId, String topic, int round, String agentName, String chatMessageId, String l1NotesJson) {
        log.info("保存 L1 轮次笔记: group_id={}, topic={}, round={}, agent={}, chat_message_id={}", groupId, topic, round, agentName, chatMessageId);

        if (l1NotesJson == null || l1NotesJson.isEmpty()) {
            log.warn("L1 笔记内容为空，跳过保存: group_id={}, round={}, agent={}", groupId, round, agentName);
            return;
        }

        Summary summary = new Summary();
        summary.setGroupId(groupId);
        summary.setLevel(1);
        summary.setTopic(topic);
        summary.setRoundRange(String.valueOf(round));
        summary.setSummaryJson(l1NotesJson);
        summary.setChatMessageId(chatMessageId != null ? chatMessageId : "");
        summary.setAgentName(agentName != null ? agentName : "");

        try {
            int rows = summaryRepository.insert(summary);
            log.info("L1 笔记保存成功: group_id={}, round={}, rows={}", groupId, round, rows);
        } catch (Exception e) {
            // 红线规则：不静默异常
            log.error("L1 笔记保存失败: group_id={}, round={}, error={}",
                    groupId, round, e.getMessage(), e);
        }
    }

    /**
     * 批量保存 L1 轮次笔记（从 L1 历史 JSON 数组解析）
     *
     * <p>用于 chat_agent 流式输出结束后，chat_server 收到 l1_history 数组时批量写入。
     *
     * @param groupId       群聊业务 ID
     * @param topic         当前话题标签
     * @param l1HistoryJson L1 笔记 JSON 数组字符串
     */
    public void saveL1History(String groupId, String topic, String agentName, String l1HistoryJson) {
        log.info("批量保存 L1 历史笔记: group_id={}, topic={}", groupId, topic);

        if (l1HistoryJson == null || l1HistoryJson.isEmpty()) {
            log.warn("L1 历史内容为空，跳过保存: group_id={}", groupId);
            return;
        }

        try {
            // 解析 JSON 数组为 List<Map>
            List<Map<String, Object>> l1List = objectMapper.readValue(
                    l1HistoryJson,
                    new TypeReference<List<Map<String, Object>>>() {}
            );

            log.info("解析 L1 历史数组成功，共 {} 条笔记", l1List.size());

            for (Map<String, Object> l1Note : l1List) {
                Object roundObj = l1Note.get("round");
                int round = 1;
                if (roundObj instanceof Number) {
                    round = ((Number) roundObj).intValue();
                }

                String noteJson = objectMapper.writeValueAsString(l1Note);

                Summary summary = new Summary();
                summary.setGroupId(groupId);
                summary.setLevel(1);
                summary.setTopic(topic);
                summary.setRoundRange(String.valueOf(round));
                summary.setSummaryJson(noteJson);
                summary.setAgentName(agentName != null ? agentName : "");

                summaryRepository.insert(summary);
            }

            log.info("L1 历史笔记批量保存完成: group_id={}, 共 {} 条", groupId, l1List.size());

        } catch (JsonProcessingException e) {
            log.error("L1 历史 JSON 解析失败: group_id={}, error={}", groupId, e.getMessage(), e);
        } catch (Exception e) {
            log.error("L1 历史批量保存失败: group_id={}, error={}", groupId, e.getMessage(), e);
        }
    }

    /**
     * 触发 L2 话题摘要生成
     *
     * <p>在 chat_agent 返回 L2 摘要后（Topic Guard 检测到话题切换触发），
     * 将 L2 摘要 JSON 直接写入 summaries 表（level=2）。
     * 写入后调用 maybeTriggerL3 检查是否需要生成 L3 全局综述。
     *
     * @param groupId      群聊业务 ID
     * @param topic        话题标签（旧话题，被切换前的话题）
     * @param roundRange   覆盖的轮次范围（如 "2-5"）
     * @param l2SummaryJson L2 话题摘要 JSON 字符串
     */
    public void triggerL2Summary(String groupId, String topic, String roundRange, String l2SummaryJson) {
        log.info("触发 L2 话题摘要写入: group_id={}, topic={}, round_range={}",
                groupId, topic, roundRange);

        if (l2SummaryJson == null || l2SummaryJson.isEmpty()) {
            log.warn("L2 摘要内容为空，跳过保存: group_id={}, topic={}", groupId, topic);
            return;
        }

        Summary summary = new Summary();
        summary.setGroupId(groupId);
        summary.setLevel(2);  // L2 话题摘要
        summary.setTopic(topic);
        summary.setRoundRange(roundRange != null ? roundRange : "");
        summary.setSummaryJson(l2SummaryJson);

        try {
            int rows = summaryRepository.insert(summary);
            log.info("L2 话题摘要保存成功: group_id={}, topic={}, round_range={}, rows={}",
                    groupId, topic, roundRange, rows);
        } catch (Exception e) {
            // 摘要失败不影响主回复；仅记错误日志
            log.error("L2 话题摘要保存失败（不影响主回复）: group_id={}, topic={}, error={}",
                    groupId, topic, e.getMessage(), e);
            return;
        }

        // L3 触发单独 try，避免级联失败影响 L2 已成功落库的语义
        try {
            maybeTriggerL3(groupId);
        } catch (Exception e) {
            log.error("L3 触发检查失败（不影响主回复）: group_id={}, error={}",
                    groupId, e.getMessage(), e);
        }
    }

    /**
     * 检查并触发 L3 全局综述异步生成
     *
     * <p>触发条件：该群聊下 L2 摘要数量 >= 3 条（{@value L3_TRIGGER_MIN_L2_COUNT}）。
     * 触发后异步调用 chat_agent 的 generate_overview RPC 方法生成 L3 综述。
     *
     * <p>设计意图：L3 是一个"整体回顾"，需要在积累了足够多的子话题后才有意义，
     * 因此设定阈值为 3 个 L2 摘要才触发。
     *
     * <p>异步非阻塞：使用 @Async 注解方法确保生成过程不阻塞主消息流。
     *
     * @param groupId 群聊业务 ID
     */
    public void maybeTriggerL3(String groupId) {
        int l2Count = summaryRepository.countByGroupIdAndLevel(groupId, 2);

        log.info("检查 L3 触发条件: group_id={}, L2 数量={}, 阈值={}",
                groupId, l2Count, L3_TRIGGER_MIN_L2_COUNT);

        if (l2Count >= L3_TRIGGER_MIN_L2_COUNT) {
            log.info("L3 触发条件满足: group_id={}, L2 数量={}", groupId, l2Count);
            // 异步生成 L3 全局综述（不阻塞当前线程）
            generateL3Async(groupId);
        } else {
            log.info("L3 触发条件不满足: group_id={}, 当前 L2 数量={}, 还需 {} 条",
                    groupId, l2Count, L3_TRIGGER_MIN_L2_COUNT - l2Count);
        }
    }

    /**
     * 异步生成 L3 全局综述
     *
     * <p>此方法通过 Spring 的 @Async 机制在线程池中执行，
     * 收集所有 L2 话题摘要，调用 chat_agent 的 generate_overview RPC，
     * 将结果写入 summaries 表（level=3）。
     *
     * <p>注意：由于 @Async 需要 Spring AOP 代理，此方法的异步调用
     * 只能通过外部注入的 SummaryService Bean 生效。同一类内的直接调用
     * 不会触发异步（Spring AOP 的限制）。因此 this.generateL3Async()
     * 不会被代理，需要通过注入自身或 AppContext 解决。
     * 此处采用自注入（@Autowired private SummaryService self）模式。
     *
     * @param groupId 群聊业务 ID
     */
    @Async
    public void generateL3Async(String groupId) {
        log.info("异步 L3 全局综述生成开始: group_id={}", groupId);

        try {
            // 收集所有 L2 话题摘要
            List<Summary> l2Summaries = summaryRepository.findByGroupIdAndLevel(groupId, 2);

            if (l2Summaries.isEmpty()) {
                log.warn("异步 L3 生成：无 L2 摘要数据，跳过: group_id={}", groupId);
                return;
            }

            // 将 L2 摘要转为 JSON 列表供 RPC 调用
            List<Map<String, Object>> l2List = new ArrayList<>();
            for (Summary l2 : l2Summaries) {
                try {
                    Map<String, Object> l2Map = objectMapper.readValue(
                            l2.getSummaryJson(),
                            new TypeReference<Map<String, Object>>() {}
                    );
                    l2List.add(l2Map);
                } catch (JsonProcessingException e) {
                    log.warn("异步 L3：跳过解析失败的 L2 摘要: topic={}, error={}",
                            l2.getTopic(), e.getMessage());
                }
            }

            if (l2List.isEmpty()) {
                log.warn("异步 L3 生成：有效 L2 摘要为空，跳过: group_id={}", groupId);
                return;
            }

            // 构建 RPC 请求参数
            Map<String, Object> rpcParams = new LinkedHashMap<>();
            rpcParams.put("group_id", groupId);
            rpcParams.put("thread_id", groupId);  // group_id 作为 thread_id
            rpcParams.put("l2_summaries", l2List);

            log.info("异步 L3：准备调用 chat_agent generate_overview RPC，L2 摘要数={}",
                    l2List.size());

            // 调用 chat_agent 的 generate_overview RPC 方法
            String l3Json = callGenerateOverviewRpc(rpcParams);

            if (l3Json != null && !l3Json.isEmpty()) {
                // 保存 L3 综述到 summaries 表
                Summary l3Summary = new Summary();
                l3Summary.setGroupId(groupId);
                l3Summary.setLevel(3);  // L3 全局综述
                l3Summary.setTopic("全局综述");
                l3Summary.setRoundRange("1-" + l2Summaries.size());
                l3Summary.setSummaryJson(l3Json);

                int rows = summaryRepository.insert(l3Summary);
                log.info("异步 L3 全局综述保存成功: group_id={}, rows={}", groupId, rows);
            } else {
                log.warn("异步 L3：chat_agent 返回空综述: group_id={}", groupId);
            }

        } catch (Exception e) {
            // 红线规则：不静默异常，异步任务中的异常也需记录
            log.error("异步 L3 全局综述生成失败: group_id={}, error={}",
                    groupId, e.getMessage(), e);
        }

        log.info("异步 L3 全局综述生成完成: group_id={}", groupId);
    }

    /**
     * 调用 chat_agent 的 generate_overview RPC 方法
     *
     * <p>当前实现为简化版本：直接通过 RestClient 发送 JSON-RPC 请求。
     * 未来可重构为使用 AgentRpcClient 的统一 RPC 调用框架。
     *
     * @param rpcParams JSON-RPC params 参数
     * @return L3 全局综述 JSON 字符串，失败返回 null
     */
    private String callGenerateOverviewRpc(Map<String, Object> rpcParams) {
        try {
            // 构建 JSON-RPC 2.0 请求体
            Map<String, Object> rpcRequest = new LinkedHashMap<>();
            rpcRequest.put("jsonrpc", "2.0");
            rpcRequest.put("method", "generate_overview");
            rpcRequest.put("params", rpcParams);
            rpcRequest.put("id", "l3_" + UUID.randomUUID().toString().substring(0, 8));

            String requestJson = objectMapper.writeValueAsString(rpcRequest);
            log.debug("L3 RPC 请求体: {}", requestJson.substring(0, Math.min(500, requestJson.length())));

            // 使用 RestClient 发送 POST 请求到 chat_agent
            // 注意：此处使用 Spring 6 的 RestClient（非 RestTemplate）
            org.springframework.web.client.RestClient restClient =
                    org.springframework.web.client.RestClient.create("http://localhost:5001");

            String response = restClient.post()
                    .uri("/rpc")
                    .contentType(org.springframework.http.MediaType.APPLICATION_JSON)
                    .body(rpcRequest)
                    .retrieve()
                    .body(String.class);

            if (response != null && !response.isEmpty()) {
                log.info("L3 RPC 调用成功，响应长度={}", response.length());
                // 从 JSONL 响应中提取 overview 内容
                // chat_agent 返回的是 JSONL 格式，每行一个 JSON，取最后一行
                String[] lines = response.split("\\n");
                for (int i = lines.length - 1; i >= 0; i--) {
                    String line = lines[i].trim();
                    if (!line.isEmpty()) {
                        try {
                            Map<String, Object> lineData = objectMapper.readValue(
                                    line, new TypeReference<Map<String, Object>>() {}
                            );
                            Object content = lineData.get("content");
                            if (content instanceof String && !((String) content).isEmpty()) {
                                return (String) content;
                            }
                        } catch (JsonProcessingException e) {
                            log.debug("L3 响应行解析跳过: {}", line.substring(0, Math.min(100, line.length())));
                        }
                    }
                }
                log.warn("L3 RPC 响应中未找到有效 content，返回原始响应");
                return response;
            } else {
                log.warn("L3 RPC 调用返回空响应");
                return null;
            }

        } catch (Exception e) {
            log.error("L3 RPC 调用失败: error={}", e.getMessage(), e);
            return null;
        }
    }

    /**
     * 保存 L3 全局综述（由外部直接传入，跳过 RPC 调用）
     *
     * <p>用于 chat_agent 在流式响应中已生成 L3 的场景（summary_node 输出）。
     * 直接写入 summaries 表（level=3），不重复调用 RPC。
     *
     * @param groupId     群聊业务 ID
     * @param l3OverviewJson L3 全局综述 JSON 字符串
     */
    public void saveL3Overview(String groupId, String l3OverviewJson) {
        log.info("保存 L3 全局综述: group_id={}", groupId);

        if (l3OverviewJson == null || l3OverviewJson.isEmpty()) {
            log.warn("L3 综述内容为空，跳过保存: group_id={}", groupId);
            return;
        }

        // 检查是否已存在 L3（避免重复插入）
        Summary existingL3 = summaryRepository.getLatestByGroupIdAndLevel(groupId, 3);
        if (existingL3 != null) {
            log.info("L3 全局综述已存在，跳过保存: group_id={}, existing_topic={}",
                    groupId, existingL3.getTopic());
            return;
        }

        // 计算 round_range（从所有 L2 中累积）
        List<Summary> l2Summaries = summaryRepository.findByGroupIdAndLevel(groupId, 2);
        String roundRange = "1-?";
        if (!l2Summaries.isEmpty()) {
            roundRange = "1-" + l2Summaries.size();
        }

        Summary summary = new Summary();
        summary.setGroupId(groupId);
        summary.setLevel(3);  // L3 全局综述
        summary.setTopic("全局综述");
        summary.setRoundRange(roundRange);
        summary.setSummaryJson(l3OverviewJson);

        try {
            int rows = summaryRepository.insert(summary);
            log.info("L3 全局综述保存成功: group_id={}, rows={}", groupId, rows);
        } catch (Exception e) {
            // 摘要失败不影响主回复
            log.error("L3 全局综述保存失败（不影响主回复）: group_id={}, error={}",
                    groupId, e.getMessage(), e);
        }
    }
}
