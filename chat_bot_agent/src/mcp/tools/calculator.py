"""
MCP 数值计算工具

使用 Python eval 安全执行数学表达式求值。
仅允许使用 math 模块中的函数，拒绝危险操作（import、os、system 等），
提供沙箱级别的安全保护。

特性：
  - 安全沙箱：仅允许 math 模块函数和基本运算符
  - 危险关键词检测：拒绝包含 import/os/system/subprocess 等危险操作的表达式
  - 友好错误提示：除以零、语法错误等给出中文说明
  - 日志记录：异常时记录 log.error
"""

import logging
import math
from typing import Any

logger = logging.getLogger(__name__)

# 危险关键词黑名单：任何包含这些关键词的表达式将被拒绝
# 防止执行系统命令、文件操作、网络访问等危险行为
_DANGEROUS_KEYWORDS: frozenset[str] = frozenset({
    "import",
    "os",
    "system",
    "subprocess",
    "exec",
    "eval",
    "compile",
    "open",
    "file",
    "__",
    "globals",
    "locals",
    "getattr",
    "setattr",
    "delattr",
    "hasattr",
    "input",
    "raw_input",
    "breakpoint",
    "memoryview",
    "bytearray",
    "bytes",
    "chr",
    "exit",
    "quit",
    "sys",
    "shutil",
    "socket",
    "http",
    "urllib",
    "requests",
    "ftp",
    "pathlib",
    "write",
    "read",
    "delete",
    "remove",
    "rmdir",
    "mkdir",
    "popen",
    "call",
    "check_output",
    "run",
})


def calculate(expression: str) -> str:
    """
    安全执行数学表达式求值

    使用 Python eval 在受限的命名空间中计算数学表达式。
    命名空间仅包含：
      - math 模块的所有函数和常量（sin、cos、sqrt、pi、e 等）
      - Python 内置的安全运算函数（abs、round、min、max、pow、sum 等）

    安全措施：
      1. 检查表达式中是否包含危险关键词（如 import、os 等）
      2. 仅允许安全的 math 模块函数和内置运算函数
      3. 所有异常均返回中文友好提示，不抛异常

    Args:
        expression: 数学表达式字符串，例如：
            "2 + 3 * 4"
            "sqrt(16) + log(100)"
            "sin(pi / 2) * cos(0)"
            "pow(2, 10) + factorial(5)"

    Returns:
        str: 计算结果文本，格式为：
            "表达式: <expression> = <result>"
        若发生错误则返回错误说明文本
    """
    # 输入校验
    if not expression or not expression.strip():
        logger.warning("calculate 收到空表达式")
        return "计算失败：表达式不能为空"

    expression = expression.strip()
    logger.info(f"开始计算表达式: '{expression}'")

    # 第一步：安全检查 —— 拒绝包含危险关键词的表达式
    expression_lower = expression.lower()
    for keyword in _DANGEROUS_KEYWORDS:
        if keyword in expression_lower:
            logger.error(f"表达式包含危险关键词 '{keyword}'，已拒绝: '{expression}'")
            return f"计算失败：表达式包含不被允许的关键词 '{keyword}'。请使用纯数学表达式，如 '2 + 3 * 4' 或 'sqrt(16)'。"

    # 第二步：构造安全的计算命名空间
    # 仅包含 math 模块和安全的 Python 内置函数
    safe_namespace: dict[str, Any] = {}

    # 将 math 模块的所有公开函数和常量加入命名空间
    for name in dir(math):
        if not name.startswith("_"):
            safe_namespace[name] = getattr(math, name)

    # 添加安全的 Python 内置函数
    safe_builtins: dict[str, Any] = {
        "abs": abs,
        "round": round,
        "min": min,
        "max": max,
        "pow": pow,
        "sum": sum,
        "int": int,
        "float": float,
        "complex": complex,
        "bool": bool,
        "len": len,
        "range": range,
        "list": list,
        "tuple": tuple,
        "str": str,
        "True": True,
        "False": False,
        "None": None,
    }
    safe_namespace.update(safe_builtins)
    # 禁止访问内置函数
    safe_namespace["__builtins__"] = {}

    try:
        # 第三步：执行求值
        result = eval(expression, {"__builtins__": {}}, safe_namespace)

        # 格式化结果
        # 对于浮点数，保留合理的小数位数
        if isinstance(result, float):
            # 检查是否为有效数值
            if math.isnan(result):
                return f"计算结果为 NaN（非数值），请检查表达式: {expression}"
            if math.isinf(result):
                return f"计算结果为无穷大，可能存在除以零: {expression}"
            # 对于接近整数的浮点数，显示整数形式
            if abs(result - round(result)) < 1e-10:
                result_str = str(round(result))
            else:
                result_str = f"{result:.10g}"
        else:
            result_str = str(result)

        logger.info(f"计算完成: '{expression}' = {result_str}")
        return f"表达式: {expression} = {result_str}"

    except ZeroDivisionError:
        logger.error(f"计算表达式时发生除以零错误: '{expression}'")
        return f"计算失败：表达式 '{expression}' 中存在除以零的操作，请检查表达式。"

    except SyntaxError as e:
        logger.error(f"计算表达式时发生语法错误: '{expression}'，详情: {e}")
        return f"计算失败：表达式 '{expression}' 语法错误，请检查括号匹配和运算符使用。详情: {e}"

    except (ValueError, TypeError, ArithmeticError) as e:
        logger.error(f"计算表达式时发生数值错误: '{expression}'，详情: {e}")
        return f"计算失败：表达式 '{expression}' 在计算时发生错误。详情: {e}"

    except NameError as e:
        logger.error(f"计算表达式时使用了未定义的变量: '{expression}'，详情: {e}")
        return f"计算失败：表达式 '{expression}' 包含未定义的变量或函数。请使用 math 模块中的函数（如 sqrt、sin、pi 等）。详情: {e}"

    except Exception as e:
        logger.error(f"计算表达式时发生未知异常: '{expression}'，详情: {e}", exc_info=True)
        return f"计算失败：表达式 '{expression}' 在计算时发生未知错误。详情: {e}"
