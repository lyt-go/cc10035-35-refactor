"""网关缓存测算与续办配置调整流程测试。

覆盖：
- MB 解析、异常状态条目估算、无效值兜底（保持既有行为）
- 一次测算只采用同轮健康与缓存配置
- 续办申请必须引用服务端保留的测算证据
- 两次调整相遇后各自结果可核对，中止一笔不让另一笔继承未生效容量
- 办结时核对实际生效轮次，边缘缓存按最终证据执行
"""
from __future__ import annotations

import pytest

from app.store import store
from app.services.edge_cache import (
    EdgeCacheService,
    estimate_cache_release,
    parse_cache_size_mb,
)
from app.services.gateway_mgmt import GatewayMgmtService, is_gateway_abnormal
from app.services.cross_module import cross_service


def _make_gateway(gateway_id: str, status: str = "离线", health: str = "异常") -> dict:
    row = {
        "id": 9000 + len(store.rows("gateway_mgmt")),
        "网关编号": gateway_id,
        "网关地址": f"http://{gateway_id}.local",
        "挂载设备数": "10",
        "上行带宽": "100",
        "下行带宽": "100",
        "健康状态": health,
        "最后心跳": "",
        "部署位置": "测试机房",
        "status": status,
        "pending": False,
        "abnormal": False,
    }
    store.rows("gateway_mgmt").append(row)
    return row


def _make_cache(gateway_id: str, size: str = "256MB", status: str = "已生效") -> dict:
    row = {
        "id": 9000 + len(store.rows("edge_cache")),
        "配置编号": f"ECA-{gateway_id}",
        "网关编号": gateway_id,
        "缓存大小": size,
        "淘汰策略": "LRU",
        "持久化开关": "on",
        "同步间隔": "60s",
        "压缩开关": "on",
        "最近刷新": "2026-11-27T00:00:00+08:00",
        "status": status,
        "pending": False,
        "abnormal": False,
    }
    store.rows("edge_cache").append(row)
    return row


# ========================
# 现行算法与既有行为
# ========================

class TestCacheSizeParsing:
    def test_parse_normal_values(self):
        assert parse_cache_size_mb("256MB") == 256
        assert parse_cache_size_mb("128MB") == 128
        assert parse_cache_size_mb("512") == 512

    def test_parse_invalid_fallback(self):
        assert parse_cache_size_mb("垃圾数据") == 256
        assert parse_cache_size_mb("") == 256
        assert parse_cache_size_mb(None) == 256
        assert parse_cache_size_mb("MB") == 256

    def test_parse_custom_default(self):
        assert parse_cache_size_mb("垃圾数据", default=128) == 128


class TestEstimateAlgorithm:
    def test_abnormal_256mb(self):
        result = estimate_cache_release(256, abnormal=True)
        assert result["测算条数"] == 5120
        assert result["释放容量MB"] == 76.8

    def test_abnormal_128mb(self):
        result = estimate_cache_release(128, abnormal=True)
        assert result["测算条数"] == 2560
        assert result["释放容量MB"] == 38.4

    def test_normal_state_zero(self):
        assert estimate_cache_release(256, abnormal=False) == {"测算条数": 0, "释放容量MB": 0}

    def test_abnormal_rule(self):
        assert is_gateway_abnormal("离线", "健康") is True
        assert is_gateway_abnormal("降级", "健康") is True
        assert is_gateway_abnormal("在线", "异常") is True
        assert is_gateway_abnormal("在线", "健康") is False


class TestExistingBehaviorKept:
    """既有失效行为保持不变：算法与兜底与原实现一致。"""

    def test_invalidate_by_gateway_health_abnormal(self):
        _make_gateway("GATE-T101", status="离线", health="异常")
        _make_cache("GATE-T101", "256MB")
        result = EdgeCacheService().invalidate_by_gateway_health("GATE-T101")
        assert result["ok"] is True
        detail = result["details"][0]
        assert detail["失效条目数"] == 5120
        assert detail["释放空间MB"] == 76.8

    def test_invalidate_by_gateway_health_normal(self):
        _make_gateway("GATE-T102", status="在线", health="健康")
        _make_cache("GATE-T102", "256MB")
        result = EdgeCacheService().invalidate_by_gateway_health("GATE-T102")
        assert result["details"][0]["失效条目数"] == 0
        assert result["details"][0]["释放空间MB"] == 0

    def test_invalidate_by_gateway_health_invalid_size_fallback(self):
        _make_gateway("GATE-T103", status="降级", health="异常")
        _make_cache("GATE-T103", "无效值")
        result = EdgeCacheService().invalidate_by_gateway_health("GATE-T103")
        # 无效值兜底 256MB → 5120 条 / 76.8MB
        assert result["details"][0]["失效条目数"] == 5120
        assert result["details"][0]["释放空间MB"] == 76.8

    def test_invalidate_cache_unchanged(self):
        _make_gateway("GATE-T104")
        cache = _make_cache("GATE-T104", "128MB")
        result = EdgeCacheService().invalidate_cache(cache["配置编号"], "session:*")
        assert result["失效条目数"] == 2560
        assert result["释放空间MB"] == 38.4


# ========================
# 测算：同轮快照与双侧解释
# ========================

class TestEstimateSameRound:
    def test_estimate_uses_same_round_snapshot(self):
        gw = _make_gateway("GATE-T201", status="离线", health="异常")
        cache = _make_cache("GATE-T201", "256MB")
        result = cross_service.estimate_gateway_cache_space("GATE-T201")
        assert result["ok"] is True
        est = result["estimate"]
        # 一次测算只采用同轮健康与缓存配置
        assert est["网关状态"] == gw["status"]
        assert est["健康状态"] == gw["健康状态"]
        assert est["配置编号"] == cache["配置编号"]
        assert est["缓存大小"] == "256MB"
        assert est["解析MB"] == 256
        assert est["异常状态"] is True
        assert est["测算条数"] == 5120
        assert est["释放容量MB"] == 76.8
        # 网关管理解释健康、边缘缓存解释容量
        assert result["健康解释"]["异常状态"] is True
        assert result["容量解释"]["解析MB"] == 256

    def test_estimate_normal_gateway_zero(self):
        _make_gateway("GATE-T202", status="在线", health="健康")
        _make_cache("GATE-T202", "256MB")
        result = cross_service.estimate_gateway_cache_space("GATE-T202")
        assert result["ok"] is True
        assert result["estimate"]["测算条数"] == 0
        assert result["estimate"]["释放容量MB"] == 0

    def test_estimate_invalid_size_fallback(self):
        _make_gateway("GATE-T203", status="降级", health="异常")
        _make_cache("GATE-T203", "不是数字")
        result = cross_service.estimate_gateway_cache_space("GATE-T203")
        assert result["estimate"]["解析MB"] == 256
        assert result["estimate"]["测算条数"] == 5120

    def test_estimate_missing_gateway_or_cache(self):
        assert cross_service.estimate_gateway_cache_space("GATE-NONE")["ok"] is False
        _make_gateway("GATE-T204")
        assert cross_service.estimate_gateway_cache_space("GATE-T204")["ok"] is False

    def test_estimate_evidence_retained_server_side(self):
        _make_gateway("GATE-T205", status="离线", health="异常")
        _make_cache("GATE-T205", "256MB")
        result = cross_service.estimate_gateway_cache_space("GATE-T205")
        estimate_id = result["estimate"]["测算编号"]
        retained = cross_service.list_cache_estimates("GATE-T205")
        assert any(e["测算编号"] == estimate_id for e in retained)


# ========================
# 续办配置调整流程
# ========================

class TestSubmitAdjustment:
    def test_submit_requires_server_estimate(self):
        _make_gateway("GATE-T301")
        _make_cache("GATE-T301")
        result = cross_service.submit_cache_adjustment("GATE-T301", "EST-9999")
        assert result["ok"] is False

    def test_submit_rejects_cross_gateway_estimate(self):
        _make_gateway("GATE-T302", status="离线", health="异常")
        _make_cache("GATE-T302")
        _make_gateway("GATE-T303", status="离线", health="异常")
        _make_cache("GATE-T303")
        est = cross_service.estimate_gateway_cache_space("GATE-T302")["estimate"]
        result = cross_service.submit_cache_adjustment("GATE-T303", est["测算编号"])
        assert result["ok"] is False

    def test_full_flow_same_round(self):
        _make_gateway("GATE-T304", status="离线", health="异常")
        cache = _make_cache("GATE-T304", "256MB")
        old_refresh = cache["最近刷新"]

        est = cross_service.estimate_gateway_cache_space("GATE-T304")["estimate"]
        submitted = cross_service.submit_cache_adjustment("GATE-T304", est["测算编号"])
        assert submitted["ok"] is True
        adj = submitted["adjustment"]
        assert adj["status"] == "待办理"
        assert adj["冲突标记"] is False
        # 服务端保留的原测算证据
        assert adj["原测算证据"]["测算条数"] == 5120
        assert adj["原测算证据"]["释放容量MB"] == 76.8

        settled = cross_service.settle_cache_adjustment(adj["调整编号"])
        assert settled["ok"] is True
        done = settled["adjustment"]
        assert done["status"] == "已办结"
        assert done["核对结果"]["轮次一致"] is True
        assert done["办理依据"]["测算条数"] == 5120
        assert done["办理依据"]["释放容量MB"] == 76.8
        # 边缘缓存按最终证据执行对应操作
        assert done["执行结果"]["失效条目数"] == 5120
        assert done["执行结果"]["释放空间MB"] == 76.8
        assert cache["最近刷新"] != old_refresh

        # 详情同时展示原测算证据与办理依据
        detail = cross_service.get_cache_adjustment(adj["调整编号"])["adjustment"]
        assert detail["原测算证据"]["测算条数"] == 5120
        assert detail["办理依据"]["测算条数"] == 5120

    def test_settle_and_abort_require_pending(self):
        _make_gateway("GATE-T305", status="离线", health="异常")
        _make_cache("GATE-T305")
        est = cross_service.estimate_gateway_cache_space("GATE-T305")["estimate"]
        adj = cross_service.submit_cache_adjustment("GATE-T305", est["测算编号"])["adjustment"]
        assert cross_service.settle_cache_adjustment(adj["调整编号"])["ok"] is True
        assert cross_service.settle_cache_adjustment(adj["调整编号"])["ok"] is False
        assert cross_service.abort_cache_adjustment(adj["调整编号"])["ok"] is False


class TestConflictAndAbort:
    """异常场景：256MB→5120条/76.8MB，另一窗口提交冲突调整，
    128MB 配置生效后办结按 2560条/38.4MB，原估算仍可追溯。"""

    def test_conflict_abort_and_final_evidence(self):
        gw = _make_gateway("GATE-T401", status="离线", health="异常")
        cache = _make_cache("GATE-T401", "256MB")

        # 窗口一：异常情况下按 256MB 测算 → 5120 条 / 76.8MB
        est_a = cross_service.estimate_gateway_cache_space("GATE-T401")["estimate"]
        assert est_a["测算条数"] == 5120
        assert est_a["释放容量MB"] == 76.8
        adj_a = cross_service.submit_cache_adjustment("GATE-T401", est_a["测算编号"])["adjustment"]

        # 另一窗口：128MB 配置正在生效，随后提交空间调整，两笔相遇
        cache["缓存大小"] = "128MB"
        cache["status"] = "已生效"
        est_b = cross_service.estimate_gateway_cache_space("GATE-T401")["estimate"]
        assert est_b["测算条数"] == 2560
        assert est_b["释放容量MB"] == 38.4
        adj_b = cross_service.submit_cache_adjustment("GATE-T401", est_b["测算编号"])["adjustment"]

        assert adj_a["冲突标记"] is True
        assert adj_b["冲突标记"] is True
        assert adj_b["调整编号"] in adj_a["冲突单号"]
        assert adj_a["调整编号"] in adj_b["冲突单号"]

        # 中止窗口一：另一笔不继承其未生效容量
        assert cross_service.abort_cache_adjustment(adj_a["调整编号"])["ok"] is True
        after_abort = cross_service.get_cache_adjustment(adj_b["调整编号"])["adjustment"]
        assert after_abort["status"] == "待办理"
        assert after_abort["办理依据"] is None

        # 办结窗口二：核对实际用的是 128MB 这一轮 → 2560 条 / 38.4MB
        settled = cross_service.settle_cache_adjustment(adj_b["调整编号"])
        assert settled["ok"] is True
        basis = settled["adjustment"]["办理依据"]
        assert basis["缓存大小"] == "128MB"
        assert basis["测算条数"] == 2560
        assert basis["释放容量MB"] == 38.4
        assert basis["测算条数"] != 5120  # 未继承已中止单的未生效容量
        # 边缘缓存按最终证据执行对应操作
        assert settled["adjustment"]["执行结果"]["失效条目数"] == 2560
        assert settled["adjustment"]["执行结果"]["释放空间MB"] == 38.4

        # 两次调整相遇后仍应能核对各自结果
        detail_a = cross_service.get_cache_adjustment(adj_a["调整编号"])["adjustment"]
        detail_b = cross_service.get_cache_adjustment(adj_b["调整编号"])["adjustment"]
        # 原估算仍能追溯
        assert detail_a["原测算证据"]["测算条数"] == 5120
        assert detail_a["原测算证据"]["释放容量MB"] == 76.8
        assert detail_a["status"] == "已中止"
        assert detail_a["办理依据"] is None
        # 冲突对方状态实时可核对
        counterpart = detail_b["冲突对方"][0]
        assert counterpart["调整编号"] == adj_a["调整编号"]
        assert counterpart["status"] == "已中止"

        # 已中止的单不能办结
        assert cross_service.settle_cache_adjustment(adj_a["调整编号"])["ok"] is False

    def test_settle_uses_final_round_after_config_change(self):
        _make_gateway("GATE-T402", status="离线", health="异常")
        cache = _make_cache("GATE-T402", "256MB")

        est = cross_service.estimate_gateway_cache_space("GATE-T402")["estimate"]
        adj = cross_service.submit_cache_adjustment("GATE-T402", est["测算编号"])["adjustment"]

        # 办结前配置被另一窗口调整为 128MB 并生效
        cache["缓存大小"] = "128MB"
        cache["status"] = "已生效"

        settled = cross_service.settle_cache_adjustment(adj["调整编号"])
        assert settled["ok"] is True
        done = settled["adjustment"]
        # 核对实际用的是哪一轮：后来使用 128MB → 2560 条 / 38.4MB
        assert done["核对结果"]["轮次一致"] is False
        assert done["核对结果"]["原测算轮次"]["缓存大小"] == "256MB"
        assert done["核对结果"]["实际生效轮次"]["缓存大小"] == "128MB"
        assert done["办理依据"]["测算条数"] == 2560
        assert done["办理依据"]["释放容量MB"] == 38.4
        # 原测算证据保留可追溯
        detail = cross_service.get_cache_adjustment(adj["调整编号"])["adjustment"]
        assert detail["原测算证据"]["测算条数"] == 5120
        assert detail["原测算证据"]["释放容量MB"] == 76.8

    def test_pending_detail_shows_current_round(self):
        _make_gateway("GATE-T403", status="离线", health="异常")
        cache = _make_cache("GATE-T403", "256MB")
        est = cross_service.estimate_gateway_cache_space("GATE-T403")["estimate"]
        adj = cross_service.submit_cache_adjustment("GATE-T403", est["测算编号"])["adjustment"]
        cache["缓存大小"] = "128MB"
        detail = cross_service.get_cache_adjustment(adj["调整编号"])["adjustment"]
        assert detail["当前轮次"]["缓存大小"] == "128MB"
        assert detail["原测算证据"]["缓存大小"] == "256MB"


class TestExplainMethods:
    def test_gateway_explains_health(self):
        _make_gateway("GATE-T501", status="降级", health="异常")
        result = GatewayMgmtService().explain_estimate_health("GATE-T501")
        assert result["ok"] is True
        assert result["异常状态"] is True
        assert "健康解释" in result

    def test_gateway_explain_missing(self):
        assert GatewayMgmtService().explain_estimate_health("GATE-NONE")["ok"] is False

    def test_cache_explains_capacity(self):
        _make_gateway("GATE-T502")
        cache = _make_cache("GATE-T502", "256MB")
        result = EdgeCacheService().explain_estimate_capacity(cache["配置编号"])
        assert result["ok"] is True
        assert result["解析MB"] == 256
        assert result["异常时测算"]["测算条数"] == 5120
        assert result["异常时测算"]["释放容量MB"] == 76.8

    def test_cache_explain_missing(self):
        assert EdgeCacheService().explain_estimate_capacity("ECA-NONE")["ok"] is False
