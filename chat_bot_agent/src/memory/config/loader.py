"""
Memory Agent Platform 配置加载器

提供三种配置加载方式，按优先级从高到低：
  1. HTTP API — 从 chat_server 远程拉取租户配置
  2. YAML 文件 — 从本地文件读取租户配置（支持 ${ENV_VAR} 环境变量替换）
  3. 环境变量 — 从环境变量构建最小可用配置（兜底）

同时提供三层配置合并能力：全局默认 → 租户覆盖 → 运行时覆盖。
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any

import httpx

from .models import (
    TenantConfig,
    TenantInfo,
    LLMConfig,
    StorageConfig,
)

logger = logging.getLogger(__name__)

# 匹配 ${VAR_NAME} 或 ${VAR_NAME:default_value} 格式的环境变量占位符
_ENV_VAR_PATTERN = re.compile(r"\$\{(\w+)(?::([^}]*))?\}")


# ============================================================
# 环境变量替换工具
# ============================================================


def _resolve_env_vars(value: str) -> str:
    """
    将字符串中的 ${ENV_VAR} 占位符替换为环境变量实际值。

    支持两种格式：
      - ${VAR_NAME}        —— 直接取值，变量不存在时抛 KeyError
      - ${VAR_NAME:默认值} —— 变量不存在时使用默认值

    Args:
        value: 包含占位符的原始字符串

    Returns:
        替换后的字符串

    Raises:
        KeyError: ${VAR_NAME} 格式且环境变量不存在时抛出
    """
    if not isinstance(value, str) or "${" not in value:
        return value

    def _replace(match: re.Match[str]) -> str:
        var_name = match.group(1)
        default_val = match.group(2)
        env_val = os.getenv(var_name)
        if env_val is not None:
            return env_val
        if default_val is not None:
            return default_val
        raise KeyError(
            f"环境变量 '{var_name}' 未设置，且未提供默认值。"
            f"请在 .env 文件或系统环境中设置该变量。"
        )

    return _ENV_VAR_PATTERN.sub(_replace, value)


def _resolve_env_in_dict(data: dict[str, Any]) -> dict[str, Any]:
    """
    递归遍历字典，对所有字符串值执行 ${ENV_VAR} 替换。

    Args:
        data: 原始字典

    Returns:
        替换后的新字典

    Raises:
        KeyError: 遇到未定义且无默认值的环境变量时抛出
    """
    resolved: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, str):
            resolved[key] = _resolve_env_vars(value)
        elif isinstance(value, dict):
            resolved[key] = _resolve_env_in_dict(value)
        elif isinstance(value, list):
            resolved[key] = [
                _resolve_env_vars(v) if isinstance(v, str) else v for v in value
            ]
        else:
            resolved[key] = value
    return resolved


# ============================================================
# 深度合并工具
# ============================================================


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """
    深度合并两个字典：override 中的值会递归覆盖 base 中的值。

    合并规则：
      - 两个值都是 dict 时，递归合并
      - 其他情况：override 覆盖 base
      - None 值视为"未设置"，不覆盖 base 中的现有值（仅顶层）
        （子字典内部的 None 值正常传递，由 Pydantic 模型处理默认值）

    Args:
        base: 基础字典（默认值）
        override: 覆盖字典（高优先级值）

    Returns:
        合并后的新字典
    """
    result = base.copy()
    for key, value in override.items():
        if value is None:
            # None 表示该字段未被显式设置，跳过覆盖
            continue
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


# ============================================================
# ConfigLoader —— 配置加载器
# ============================================================


class ConfigLoader:
    """
    配置加载器，支持 HTTP / YAML / ENV 三种加载方式。

    典型用法::

        loader = ConfigLoader()

        # 方式 1：从 chat_server 拉取
        tenant = await loader.load_from_server("http://localhost:5000", "alpha")

        # 方式 2：从本地 YAML 加载
        tenant = loader.load_from_yaml("/etc/memory/tenant_alpha.yaml")

        # 方式 3：从环境变量兜底
        tenant = loader.load_from_env()

        # 三层合并
        merged = loader.build_tenant_config(
            global_defaults=default_tenant,
            tenant_override={"storage": {"neo4j_uri": "bolt://custom:7687"}},
            runtime_override={"ingest": {"auto_ingest": False}},
        )
    """

    # ----------------------------------------------------------
    # 从 chat_server HTTP API 加载
    # ----------------------------------------------------------

    async def load_from_server(
        self,
        server_url: str,
        tenant_id: str,
        *,
        timeout: float = 10.0,
    ) -> TenantConfig:
        """
        从 chat_server 的 HTTP API 拉取租户配置。

        请求 GET {server_url}/api/memory/tenants/{tenant_id}，
        成功则解析为 TenantConfig 返回；
        失败时记录警告日志并返回默认配置（降级，不抛异常）。

        Args:
            server_url: chat_server 的基础 URL（如 "http://localhost:5000"）
            tenant_id: 要加载的租户 ID
            timeout: HTTP 请求超时时间（秒），默认 10 秒

        Returns:
            加载成功返回租户配置，失败返回全默认 TenantConfig
        """
        url = f"{server_url.rstrip('/')}/api/memory/tenants/{tenant_id}"
        logger.info(f"从 chat_server 加载租户配置：tenant_id={tenant_id}, url={url}")

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.get(url)
                response.raise_for_status()
                raw_data = response.json()

            logger.info(
                f"成功从 chat_server 加载租户配置：tenant_id={tenant_id}, "
                f"字段数={len(raw_data)}"
            )
            return TenantConfig.model_validate(raw_data)

        except httpx.HTTPStatusError as e:
            logger.warning(
                f"chat_server 返回 HTTP {e.response.status_code}："
                f"tenant_id={tenant_id}，降级为默认配置"
            )
        except httpx.RequestError as e:
            logger.warning(
                f"无法连接 chat_server ({url})：{e}，降级为默认配置"
            )
        except httpx.TimeoutException:
            logger.warning(
                f"chat_server 请求超时 ({timeout}s)：tenant_id={tenant_id}，降级为默认配置"
            )
        except Exception as e:
            logger.error(
                f"加载租户配置时发生未预期错误：{type(e).__name__}: {e}，降级为默认配置"
            )

        # 降级：返回全默认配置，确保服务不会因为配置加载失败而无法启动
        fallback = TenantConfig(tenant=TenantInfo(id=tenant_id, name=tenant_id))
        logger.info(f"已为 tenant_id={tenant_id} 生成降级默认配置")
        return fallback

    # ----------------------------------------------------------
    # 从本地 YAML 文件加载
    # ----------------------------------------------------------

    def load_from_yaml(self, path: str | Path) -> TenantConfig:
        """
        从本地 YAML 文件加载租户配置。

        自动处理 ${ENV_VAR} 和 ${ENV_VAR:默认值} 占位符替换。
        解析失败时抛出异常（YAML 文件是显式配置来源，不应静默降级）。

        Args:
            path: YAML 文件路径

        Returns:
            TenantConfig 实例

        Raises:
            FileNotFoundError: 文件不存在
            ValueError: YAML 格式无效或内容不符合模型定义
        """
        path = Path(path)
        logger.info(f"从 YAML 文件加载租户配置：path={path}")

        if not path.exists():
            raise FileNotFoundError(f"配置文件不存在：{path}")

        try:
            import yaml
        except ImportError:
            raise ImportError(
                "需要安装 PyYAML 来支持 YAML 配置加载。请执行：pip install pyyaml"
            )

        try:
            with open(path, "r", encoding="utf-8") as f:
                raw_data = yaml.safe_load(f)
        except yaml.YAMLError as e:
            raise ValueError(f"YAML 解析失败：{path}\n{e}")

        if raw_data is None:
            logger.warning(f"YAML 文件为空：{path}，使用默认配置")
            return TenantConfig()

        if not isinstance(raw_data, dict):
            raise ValueError(f"YAML 顶层必须是一个字典，实际为 {type(raw_data).__name__}")

        # 执行环境变量替换
        try:
            resolved_data = _resolve_env_in_dict(raw_data)
        except KeyError as e:
            raise ValueError(
                f"配置文件 {path} 中的环境变量占位符无法解析：{e}"
            ) from e

        logger.info(f"成功从 YAML 加载租户配置：path={path}")
        return TenantConfig.model_validate(resolved_data)

    # ----------------------------------------------------------
    # 从环境变量构建最小可用配置（兜底）
    # ----------------------------------------------------------

    def load_from_env(self) -> TenantConfig:
        """
        从环境变量构建最小可用配置。

        适用于没有 YAML 文件也没有 chat_server 时的兜底场景。
        所有未设置的环境变量均使用模型默认值。

        环境变量映射：
          NEO4J_URI       → storage.neo4j_uri
          NEO4J_USER      → storage.neo4j_user
          NEO4J_PASSWORD  → storage.neo4j_password
          MILVUS_HOST     → storage.milvus_host
          MILVUS_PORT     → storage.milvus_port
          LLM_API_KEY     → llm.api_key
          LLM_BASE_URL    → llm.base_url
          FALLBACK_API_KEY → llm.fallback_api_key
          REDIS_PREFIX    → storage.redis_prefix
          SQLITE_PATH     → storage.sqlite_path

        Returns:
            TenantConfig 实例（全默认值 + 环境变量覆盖）
        """
        logger.info("从环境变量构建兜底配置")

        # 构建各部分 dict，只包含环境变量中实际设置的字段
        storage_overrides: dict[str, Any] = {}
        llm_overrides: dict[str, Any] = {}

        # --- 存储环境变量 ---
        if os.getenv("NEO4J_URI"):
            storage_overrides["neo4j_uri"] = os.getenv("NEO4J_URI")
        if os.getenv("NEO4J_USER"):
            storage_overrides["neo4j_user"] = os.getenv("NEO4J_USER")
        if os.getenv("NEO4J_PASSWORD"):
            storage_overrides["neo4j_password"] = os.getenv("NEO4J_PASSWORD")
        if os.getenv("MILVUS_HOST"):
            storage_overrides["milvus_host"] = os.getenv("MILVUS_HOST")
        if os.getenv("MILVUS_PORT"):
            storage_overrides["milvus_port"] = os.getenv("MILVUS_PORT")
        if os.getenv("REDIS_PREFIX"):
            storage_overrides["redis_prefix"] = os.getenv("REDIS_PREFIX")
        if os.getenv("SQLITE_PATH"):
            storage_overrides["sqlite_path"] = os.getenv("SQLITE_PATH")

        # --- LLM 环境变量 ---
        if os.getenv("LLM_API_KEY"):
            llm_overrides["api_key"] = os.getenv("LLM_API_KEY")
        if os.getenv("LLM_BASE_URL"):
            llm_overrides["base_url"] = os.getenv("LLM_BASE_URL")
        if os.getenv("FALLBACK_API_KEY"):
            llm_overrides["fallback_api_key"] = os.getenv("FALLBACK_API_KEY")

        # --- 租户标识 ---
        tenant_name = os.getenv("TENANT_NAME", "env-default")

        tenant = TenantConfig(
            tenant=TenantInfo(
                id=os.getenv("TENANT_ID", "env-default"),
                name=tenant_name,
            ),
            storage=StorageConfig(**storage_overrides) if storage_overrides else StorageConfig(),
            llm=LLMConfig(**llm_overrides) if llm_overrides else LLMConfig(),
        )

        logger.info(
            f"已从环境变量构建兜底配置：tenant_id={tenant.tenant.id}, "
            f"storage_keys={list(storage_overrides.keys())}, "
            f"llm_keys={list(llm_overrides.keys())}"
        )
        return tenant

    # ----------------------------------------------------------
    # 三层配置合并
    # ----------------------------------------------------------

    def build_tenant_config(
        self,
        global_defaults: TenantConfig,
        tenant_override: dict[str, Any] | TenantConfig | None = None,
        runtime_override: dict[str, Any] | None = None,
    ) -> TenantConfig:
        """
        三层配置合并：全局默认 → 租户覆盖 → 运行时覆盖。

        合并策略（由低到高优先级）：
          1. global_defaults — 全局默认配置（所有租户共享的兜底值）
          2. tenant_override — 租户级覆盖（来自租户 YAML / 数据库等来源）
          3. runtime_override — 运行时覆盖（API 调用参数、环境变量等临时覆盖）

        合并为深度合并，嵌套 dict 会递归合并而非整层替换。

        Args:
            global_defaults: 全局默认 TenantConfig
            tenant_override: 租户级覆盖配置，可为 TenantConfig 或 dict
            runtime_override: 运行时覆盖参数字典

        Returns:
            合并后的 TenantConfig 实例

        Raises:
            ValueError: 合并后的数据无法通过 Pydantic 校验时抛出
        """
        logger.info(
            f"执行三层配置合并：tenant_id={global_defaults.tenant.id}, "
            f"租户覆盖={'有' if tenant_override else '无'}, "
            f"运行时覆盖={'有' if runtime_override else '无'}"
        )

        # 第 1 层：全局默认 → dict
        base_dict = global_defaults.model_dump(exclude_unset=False)

        # 第 2 层：租户覆盖
        if tenant_override is not None:
            if isinstance(tenant_override, TenantConfig):
                # 使用 exclude_defaults=True：只保留租户显式覆盖的字段，
                # 避免租户配置中的默认值错误覆盖全局默认值
                override_dict = tenant_override.model_dump(exclude_defaults=True)
            elif isinstance(tenant_override, dict):
                override_dict = tenant_override
            else:
                raise TypeError(
                    f"tenant_override 类型必须为 TenantConfig 或 dict，"
                    f"实际为 {type(tenant_override).__name__}"
                )
            base_dict = _deep_merge(base_dict, override_dict)
            logger.debug("已合并租户覆盖层")

        # 第 3 层：运行时覆盖（最高优先级）
        if runtime_override is not None:
            base_dict = _deep_merge(base_dict, runtime_override)
            logger.debug("已合并运行时覆盖层")

        try:
            merged = TenantConfig.model_validate(base_dict)
        except Exception as e:
            raise ValueError(
                f"三层配置合并后校验失败：{e}\n合并结果：{base_dict}"
            ) from e

        logger.info(
            f"三层合并完成：tenant_id={merged.tenant.id}, "
            f"name={merged.tenant.name}"
        )
        return merged

    # ----------------------------------------------------------
    # 便捷方法：一次性加载并合并
    # ----------------------------------------------------------

    async def load_and_merge(
        self,
        tenant_id: str,
        *,
        server_url: str | None = None,
        yaml_path: str | Path | None = None,
        runtime_override: dict[str, Any] | None = None,
    ) -> TenantConfig:
        """
        便捷方法：按优先级尝试多种来源加载配置，并应用运行时覆盖。

        加载优先级（存在多个来源时，第一个成功的生效）：
          1. server_url（HTTP API）
          2. yaml_path（本地 YAML）
          3. 环境变量（兜底）

        加载完成后，再应用 runtime_override 作为最高优先级覆盖。

        Args:
            tenant_id: 租户 ID
            server_url: chat_server URL，None 表示跳过
            yaml_path: YAML 文件路径，None 表示跳过
            runtime_override: 运行时覆盖参数字典

        Returns:
            合并后的 TenantConfig 实例
        """
        logger.info(f"加载并合并租户配置：tenant_id={tenant_id}")

        tenant_config: TenantConfig | None = None

        # 尝试 HTTP API
        if server_url is not None:
            tenant_config = await self.load_from_server(server_url, tenant_id)
            if tenant_config is not None:
                logger.info(f"通过 HTTP API 成功获取配置：{tenant_id}")
            else:
                logger.warning(f"HTTP API 返回空配置：{tenant_id}，尝试下一个来源")

        # 尝试 YAML 文件
        if tenant_config is None and yaml_path is not None:
            try:
                tenant_config = self.load_from_yaml(yaml_path)
                logger.info(f"通过 YAML 成功加载配置：{tenant_id}")
            except FileNotFoundError:
                logger.warning(f"YAML 文件不存在：{yaml_path}，尝试下一个来源")
            except Exception as e:
                logger.error(f"YAML 加载失败：{e}，尝试下一个来源")

        # 兜底：环境变量
        if tenant_config is None:
            tenant_config = self.load_from_env()
            # 覆盖 tenant_id
            tenant_config = tenant_config.model_copy(
                update={"tenant": TenantInfo(id=tenant_id, name=tenant_id)}
            )
            logger.info(f"通过环境变量构建兜底配置：{tenant_id}")

        # 应用运行时覆盖
        if runtime_override is not None:
            tenant_dict = tenant_config.model_dump()
            merged_dict = _deep_merge(tenant_dict, runtime_override)
            tenant_config = TenantConfig.model_validate(merged_dict)
            logger.info(f"已应用运行时覆盖：keys={list(runtime_override.keys())}")

        return tenant_config
