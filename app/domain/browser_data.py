from dataclasses import dataclass, field
from typing import List,Dict

from app.domain.logpoint_data import LogPointData
from app.domain.network_request import NetworkRequest
from app.domain.network_response import NetworkResponse
from app.domain.script import Script


@dataclass
class BrowserData:
    request_list:List[NetworkRequest] = field(default_factory=list)
    response_list:List[NetworkResponse] = field(default_factory=list)

    scripts_list:List[Script] = field(default_factory=list)

    # 导航世代计数，每次主 frame 导航/刷新 +1
    navigation_epoch: int = 0

    logpoint_list:List[dict] = field(default_factory=list)
    console_list:Dict[str,List[LogPointData]] = field(default_factory=dict)

    hook_registry:List[str] = field(default_factory=list)

    def clear_for_navigation(self):
        """
        主 frame 导航/刷新时清空网络与脚本数据：
        - 旧的 request_id / script_id 已失效，避免 LLM 拿旧 ID 查询过期证据
        - logpoint / hook 注册信息保留（hook 会在导航后重新注入）
        """
        self.navigation_epoch += 1
        self.request_list.clear()
        self.response_list.clear()
        self.scripts_list.clear()
