package com.chatsystem.service;

import com.chatsystem.model.ModelConfig;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 抓取结果 AI 格式化 —— 按用户指定的目标输出格式（text→JSON、markdown→Markdown、html→可预览 Markdown）
 * 将非标准化的抓取/提取结果整理为标准输出。
 */
@Service
public class ScrapeFormatService {

    private static final Logger log = LoggerFactory.getLogger(ScrapeFormatService.class);
    private static final Duration CONNECT_TIMEOUT = Duration.ofSeconds(10);
    private static final Duration READ_TIMEOUT = Duration.ofSeconds(120);
    private static final String ANTHROPIC_VERSION = "2023-06-01";
    private static final int MAX_INPUT_CHARS = 60000;
    private static final int MAX_OUTPUT_TOKENS = 8192;
    private static final Set<String> FETCH_OUTPUT_FORMATS = Set.of("text", "markdown", "html");
    private static final Pattern JSON_FENCE = Pattern.compile("^```(?:json)?\\s*([\\s\\S]*?)\\s*```\\s*$", Pattern.CASE_INSENSITIVE);

    private final ModelConfigService modelConfigService;
    private final ObjectMapper objectMapper = new ObjectMapper();
    private final HttpClient httpClient = HttpClient.newBuilder()
            .connectTimeout(CONNECT_TIMEOUT)
            .build();

    public ScrapeFormatService(ModelConfigService modelConfigService) {
        this.modelConfigService = modelConfigService;
    }

    public Map<String, Object> format(
            Long modelConfigId,
            String source,
            String outputFormat,
            String content,
            String url,
            String instruction) {
        if (content == null || content.isBlank()) {
            throw new IllegalArgumentException("content 不能为空");
        }
        String normalizedSource = normalizeSource(source);
        String normalizedOutput = normalizeOutputFormat(normalizedSource, outputFormat);
        ModelConfig config = resolveTextModel(modelConfigId);
        boolean inputTruncated = content.length() > MAX_INPUT_CHARS;
        String input = inputTruncated ? content.substring(0, MAX_INPUT_CHARS) : content;

        String systemPrompt = buildSystemPrompt(normalizedSource, normalizedOutput);
        String userPrompt = buildUserPrompt(normalizedSource, normalizedOutput, input, url, instruction);

        long start = System.currentTimeMillis();
        String raw = callLlm(config, systemPrompt, userPrompt);
        String formatted = postProcessOutput(raw, normalizedOutput);
        long elapsed = System.currentTimeMillis() - start;

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("formatted", formatted);
        result.put("source", normalizedSource);
        result.put("output_format", normalizedOutput);
        result.put("model", config.getModel());
        result.put("model_config_id", config.getId());
        result.put("model_name", config.getName());
        result.put("elapsed_ms", elapsed);
        result.put("input_truncated", inputTruncated);
        return result;
    }

    private String normalizeSource(String source) {
        if (source == null || source.isBlank()) {
            return "fetch";
        }
        String s = source.trim().toLowerCase();
        if (!"fetch".equals(s) && !"select".equals(s)) {
            throw new IllegalArgumentException("source 仅支持 fetch 或 select");
        }
        return s;
    }

    /**
     * 目标输出格式：fetch 跟随任务 output（text/markdown/html）；select 固定为 json。
     */
    private String normalizeOutputFormat(String source, String outputFormat) {
        if ("select".equals(source)) {
            return "json";
        }
        if (outputFormat == null || outputFormat.isBlank()) {
            return "text";
        }
        String normalized = outputFormat.trim().toLowerCase();
        if ("json".equals(normalized)) {
            return "text";
        }
        if (!FETCH_OUTPUT_FORMATS.contains(normalized)) {
            throw new IllegalArgumentException("output_format 仅支持 text、markdown、html");
        }
        return normalized;
    }

    private ModelConfig resolveTextModel(Long modelConfigId) {
        ModelConfig config;
        if (modelConfigId != null) {
            config = modelConfigService.getTextModelById(modelConfigId);
        } else {
            config = modelConfigService.findDefaultTextModel()
                    .orElseThrow(() -> new IllegalArgumentException("未找到 text（文本）类型模型，请先在「模型」页面添加"));
        }
        if (config.getApiKey() == null || config.getApiKey().isBlank()) {
            throw new IllegalArgumentException("模型 API Key 未配置");
        }
        return config;
    }

    private String buildSystemPrompt(String source, String outputFormat) {
        if ("select".equals(source) || "json".equals(outputFormat)) {
            return """
                    你是 JSON 数据清洗与规范化助手。
                    用户给你的输入是网页结构化提取结果，可能格式不规范、字段冗余或含无效值。
                    你的任务：输出一份标准、合法、可被 JSON 解析器直接解析的 JSON。

                    要求：
                    - 只输出 JSON 文本，不要 Markdown 代码块，不要解释性文字，不要前后缀
                    - 保留所有有效字段与记录；去除明显重复项与无意义空值
                    - 数组元素结构尽量统一，字段类型保持一致
                    - 不要编造输入中不存在的数据
                    """;
        }
        return switch (outputFormat) {
            case "markdown" -> """
                    你是 Markdown 规范化助手。
                    用户给你的输入是从网页抓取到的 Markdown，可能不完整、层级混乱或混有噪音。
                    你的任务：输出标准、规范、可直接在 Markdown 预览器中渲染的 Markdown。

                    要求：
                    - 只输出 Markdown 正文，不要用代码块包裹整个文档
                    - 使用规范的标题层级（# / ## / ###），列表与表格符合 CommonMark / GFM 语法
                    - 去除导航栏、页脚、广告等无关噪音，保留正文与关键信息
                    - 不要编造原文中不存在的内容
                    """;
            case "html" -> """
                    你是 HTML 转 Markdown 专家。
                    用户给你的输入是从网页抓取到的 HTML，可能含冗余标签、内联样式或页面噪音。
                    你的任务：转换为标准、干净、可直接预览渲染的 Markdown。

                    要求：
                    - 只输出 Markdown，不要输出 HTML，不要用代码块包裹整个文档
                    - 保留正文语义结构（标题、段落、列表、表格、链接）
                    - 去除 script/style/nav/footer/广告等无关内容
                    - 图片尽量转为 ![alt](url)；链接使用 [text](url) 形式
                    - 规范标题层级，确保常见 Markdown 预览器可正确显示
                    - 不要编造原文中不存在的内容
                    """;
            default -> """
                    你是数据结构化助手。
                    用户给你的输入是从网页抓取到的非结构化纯文本，可能杂乱、含噪音或缺少清晰字段边界。
                    你的任务：从中提取关键信息，输出一份标准、合法、可被 JSON 解析器直接解析的 JSON。

                    要求：
                    - 只输出 JSON 文本，不要 Markdown 代码块，不要解释性文字，不要前后缀
                    - 根据内容合理选择 object 或 array 结构；字段名简洁明确
                    - 去除导航、广告、页脚等噪音后只保留有效信息
                    - 不要编造输入中不存在的信息；无法确定的字段可省略或设为 null
                    """;
        };
    }

    private String buildUserPrompt(String source, String outputFormat, String content, String url, String instruction) {
        StringBuilder sb = new StringBuilder();
        if (url != null && !url.isBlank()) {
            sb.append("来源 URL：").append(url.trim()).append("\n");
        }
        sb.append("目标输出格式：").append(describeOutputFormat(source, outputFormat)).append("\n\n");

        if ("select".equals(source) || "json".equals(outputFormat)) {
            sb.append("待整理的提取结果（原始 JSON，可能不规范）：\n");
        } else {
            sb.append(switch (outputFormat) {
                case "markdown" -> "待整理的抓取内容（原始 Markdown，可能不规范）：\n";
                case "html" -> "待整理的抓取内容（原始 HTML，可能不规范）：\n";
                default -> "待整理的抓取内容（原始纯文本，非结构化）：\n";
            });
        }
        sb.append(content);
        if (instruction != null && !instruction.isBlank()) {
            sb.append("\n\n额外要求：\n").append(instruction.trim());
        }
        return sb.toString();
    }

    private String describeOutputFormat(String source, String outputFormat) {
        if ("select".equals(source) || "json".equals(outputFormat)) {
            return "json（标准 JSON）";
        }
        return switch (outputFormat) {
            case "markdown" -> "markdown（标准 Markdown，可直接预览）";
            case "html" -> "markdown（由 HTML 转换的标准可预览 Markdown）";
            default -> "json（由纯文本结构化的标准 JSON）";
        };
    }

    private String postProcessOutput(String raw, String outputFormat) {
        if (raw == null) {
            return "";
        }
        String trimmed = raw.trim();
        if ("json".equals(outputFormat) || "text".equals(outputFormat)) {
            return stripJsonCodeFence(trimmed);
        }
        return trimmed;
    }

    private String stripJsonCodeFence(String text) {
        Matcher matcher = JSON_FENCE.matcher(text);
        if (matcher.matches()) {
            return matcher.group(1).trim();
        }
        if (text.startsWith("```")) {
            int firstNewline = text.indexOf('\n');
            int lastFence = text.lastIndexOf("```");
            if (firstNewline > 0 && lastFence > firstNewline) {
                return text.substring(firstNewline + 1, lastFence).trim();
            }
        }
        return text;
    }

    private String callLlm(ModelConfig config, String systemPrompt, String userPrompt) {
        String provider = config.getProvider() == null ? "" : config.getProvider().trim().toLowerCase();
        if (!"anthropic".equals(provider) && !"openai".equals(provider)) {
            throw new IllegalArgumentException("不支持的模型提供商: " + provider);
        }
        try {
            String endpoint = resolveEndpoint(provider, config.getBaseUrl().trim());
            String body = buildChatBody(provider, config.getModel().trim(), systemPrompt, userPrompt);
            HttpRequest.Builder builder = HttpRequest.newBuilder()
                    .uri(URI.create(endpoint))
                    .timeout(READ_TIMEOUT)
                    .header("Content-Type", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofString(body, StandardCharsets.UTF_8));
            if ("anthropic".equals(provider)) {
                builder.header("x-api-key", config.getApiKey().trim());
                builder.header("anthropic-version", ANTHROPIC_VERSION);
            } else {
                builder.header("Authorization", "Bearer " + config.getApiKey().trim());
            }

            HttpResponse<String> response = httpClient.send(builder.build(), HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() < 200 || response.statusCode() >= 300) {
                log.warn("AI 格式化失败: status={}, body={}", response.statusCode(), response.body());
                throw new RuntimeException(parseErrorMessage(response.body(), response.statusCode()));
            }
            return extractContent(provider, response.body());
        } catch (RuntimeException e) {
            throw e;
        } catch (Exception e) {
            log.error("AI 格式化异常: {}", e.getMessage(), e);
            throw new RuntimeException("AI 格式化失败: " + e.getMessage(), e);
        }
    }

    private String resolveEndpoint(String provider, String baseUrl) {
        String url = baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
        String suffix = "anthropic".equals(provider) ? "/messages" : "/chat/completions";
        if (url.endsWith(suffix)) {
            return url;
        }
        return url + suffix;
    }

    private String buildChatBody(String provider, String model, String systemPrompt, String userPrompt) throws Exception {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("model", model);
        body.put("max_tokens", MAX_OUTPUT_TOKENS);
        if ("anthropic".equals(provider)) {
            body.put("system", systemPrompt);
            body.put("messages", List.of(Map.of("role", "user", "content", userPrompt)));
        } else {
            body.put("messages", List.of(
                    Map.of("role", "system", "content", systemPrompt),
                    Map.of("role", "user", "content", userPrompt)
            ));
        }
        return objectMapper.writeValueAsString(body);
    }

    @SuppressWarnings("unchecked")
    private String extractContent(String provider, String responseBody) throws Exception {
        Map<String, Object> json = objectMapper.readValue(responseBody, Map.class);
        if ("anthropic".equals(provider)) {
            Object content = json.get("content");
            if (content instanceof List<?> items && !items.isEmpty() && items.get(0) instanceof Map<?, ?> block) {
                Object text = block.get("text");
                if (text != null) {
                    return text.toString().trim();
                }
            }
            throw new RuntimeException("模型响应格式异常（Anthropic）");
        }
        Object choices = json.get("choices");
        if (choices instanceof List<?> list && !list.isEmpty() && list.get(0) instanceof Map<?, ?> choice) {
            Object message = choice.get("message");
            if (message instanceof Map<?, ?> msg) {
                Object content = msg.get("content");
                if (content != null) {
                    return content.toString().trim();
                }
            }
        }
        throw new RuntimeException("模型响应格式异常（OpenAI 兼容）");
    }

    private String parseErrorMessage(String body, int status) {
        if (body == null || body.isBlank()) {
            return "请求失败，HTTP " + status;
        }
        try {
            @SuppressWarnings("unchecked")
            Map<String, Object> json = objectMapper.readValue(body, Map.class);
            Object error = json.get("error");
            if (error instanceof Map<?, ?> errMap) {
                Object msg = errMap.get("message");
                if (msg != null) {
                    return "HTTP " + status + ": " + msg;
                }
            }
        } catch (Exception ignored) {
            // fall through
        }
        String snippet = body.length() > 120 ? body.substring(0, 120) + "…" : body;
        return "HTTP " + status + ": " + snippet;
    }
}
