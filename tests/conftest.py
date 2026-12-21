import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (str(ROOT), str(ROOT / "scripts")):
    if path not in sys.path:
        sys.path.insert(0, path)

# 脚本模块导入时会构造 OpenAI 客户端；单元测试全部 mock，不发起真实请求
os.environ.setdefault("ZHIPU_API_KEY", "test-key")
os.environ.setdefault("ZHIPU_MODEL", "test-model")
os.environ.setdefault("ZHIPU_BASE_URL", "https://open.bigmodel.cn/api/paas/v4/")
os.environ.setdefault("TENCENT_MAP_KEY", "test-tencent-key")
os.environ.setdefault("BOCHA_API_KEY", "test-key")
