"""业务路由汇总：专用工作流路由模块先于通用资源模块注册。

``app.main`` 统一遍历 ``ROUTERS`` 并调用每个模块的 ``router`` 属性。
"""
from __future__ import annotations

from app.routers import disclosure, resource

ROUTERS = [disclosure, resource]
