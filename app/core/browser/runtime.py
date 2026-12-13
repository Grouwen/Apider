import json

from playwright.async_api import Page, CDPSession

from app.domain.browser_data import BrowserData


class Runtime:
    def __init__(self, page: Page, cdp: CDPSession, data: BrowserData):
        self.page: Page = page
        self.cdp: CDPSession = cdp
        self.data: BrowserData = data

        page.on("framenavigated", self._handle_navigated)
        # 依赖 cdp 会话已执行 Page.enable
        cdp.on("Page.frameNavigated", self._handle_frame_navigated)

    def _handle_frame_navigated(self, params: dict):
        """
        CDP Page.frameNavigated 只在整页跳转/刷新（跨文档导航）时触发。
        SPA 的 pushState / hash 路由切换属于同文档导航（对应 Page.navigatedWithinDocument），
        此时旧 script_id / request_id 仍然有效，且不会重新触发 scriptParsed，所以不能清理。
        """
        if params.get("frame", {}).get("parentId"):
            return  # 子 frame 跳转不影响主 frame 的脚本与请求
        self.data.clear_for_navigation()

    async def _handle_navigated(self, frame):
        if frame.parent_frame is not None:
            return
        for hook in self.data.hook_registry:
            await self.page.evaluate(hook)

    async def add_hook(self, js_code: str):
        self.data.hook_registry.append(js_code)
        await self.page.evaluate(js_code)

    async def get_hook_data_by_id(self, hook_id: str):
        js_code = f"() => window.__agent_hooks__?.['{hook_id}'] || []"
        records = await self.page.evaluate(js_code)
        return records

    async def execute_js(self, js_code: str):
        wrapped = f"""
        (async () => {{
            try {{
                return await eval({json.dumps(js_code)});
            }} catch(e) {{
                return {{ __error: true, message: e.message, stack: e.stack }};
            }}
        }})()
        """

        resp = await self.cdp.send('Runtime.evaluate', {
            'expression': wrapped,
            'awaitPromise': True,
            'returnByValue': True,
            'userGesture': True,
        })

        return resp
