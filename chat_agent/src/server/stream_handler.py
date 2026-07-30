"""
流式响应处理模块（架构修正版）

封装 FastAPI StreamingResponse，实现 JSONL（JSON Lines）格式流式输出。
每个事件自动附加 chunk_seq 序号，支持断点续流。

事件格式规范：
  chunk:     {"agent_name":"物理学家","content":"量子","type":"chunk","round":1,"chunk_seq":1}
  done:      {"agent_name":"物理学家","type":"done","round":1,"chunk_seq":50}
  tts_pending: {"agent_name":"物理学家","type":"tts_pending","round":1}
  sync_reply: {"agent_name":"物理学家","type":"sync_reply","content":"全文","round":1,"message_id":"msg_xxx"}
  round_end: {"type":"round_end","round":1,"l1_notes":{},"chunk_seq":51}
  summary:   {"type":"summary","content":"...","chunk_seq":52}
"""

import json
import logging
from typing import Any, AsyncIterator, Dict

from starlette.responses import StreamingResponse

logger = logging.getLogger(__name__)


class StreamingJSONLResponse:
    """
    流式 JSONL 响应封装类（带 chunk_seq 自动序号）。

    将异步生成器中的事件字典逐行序列化为 JSON bytes，
    为每个事件自动附加递增的 chunk_seq，通过 StreamingResponse 返回。
    """

    MEDIA_TYPE = "application/x-ndjson"

    async def _encode_stream(
        self, event_iterator: AsyncIterator[Dict[str, Any]]
    ) -> AsyncIterator[bytes]:
        """
        将事件字典迭代器转换为 JSON bytes 流，自动附加 chunk_seq。

        每个事件会被添加 chunk_seq 字段，从 1 开始递增。
        """
        chunk_seq = 0
        async for event in event_iterator:
            try:
                chunk_seq += 1
                # 只在事件未预设 chunk_seq 时自动添加
                if "chunk_seq" not in event:
                    event["chunk_seq"] = chunk_seq
                evt_type = event.get("type", "?")
                evt_content = event.get("content", "")
                logger.info(
                    "[TRACE-CHUNK] JSONL #%d | type=%s | agent=%s | content=%r",
                    chunk_seq, evt_type, event.get("agent_name", "?"),
                    evt_content[:40] if evt_type == "chunk" else "-",
                )
                json_str = json.dumps(event, ensure_ascii=False)
                yield (json_str + "\n").encode("utf-8")
            except (TypeError, ValueError) as e:
                logger.error(
                    "JSONL 序列化失败，跳过该事件。chunk_seq=%d，错误=%s",
                    chunk_seq, str(e),
                )
                continue

    def response(
        self, event_iterator: AsyncIterator[Dict[str, Any]]
    ) -> StreamingResponse:
        """创建 StreamingResponse 实例"""
        return StreamingResponse(
            self._encode_stream(event_iterator),
            media_type=self.MEDIA_TYPE,
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
