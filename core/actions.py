import time
import logging

class AtomicActions:
    """
    底层原子操作库
    封装 uiautomator2 的基础交互动作，实现 BasePage 的所有功能。
    """
    def __init__(self, driver):
        self.d = driver
        self.logger = logging.getLogger("Actions")

    def _get_obj(self, **selector):
        """内部工具：识别是 xpath 还是常规定位"""
        if 'xpath' in selector:
            return self.d.xpath(selector['xpath'])
        return self.d(**selector)

    def click(self, **selector):
        self._get_obj(**selector).click()

    def click_if_exists(self, **selector):
        obj = self._get_obj(**selector)
        if obj.exists:
            obj.click()

    def input_text(self, text, **selector):
        obj = self._get_obj(**selector)
        if 'xpath' in selector:
            obj.click() # 获取焦点
        self.d.send_keys(text)

    def swipe(self, direction):
        self.d.swipe_ext(direction)

    def wait(self, seconds):
        time.sleep(float(seconds))

    def launch_app(self, package):
        self.d.app_start(package)

    def stop_app(self, package):
        self.d.app_stop(package)

    def press_key(self, key_name):
        self.d.press(key_name.lower())

    def click_coords(self, x, y):
        self.d.click(int(x), int(y))

    def click_percent(self, x_p, y_p):
        w, h = self.d.window_size()
        self.d.click(int(w * float(x_p) / 100), int(h * float(y_p) / 100))

    def assert_text(self, text):
        if not self.d(textContains=text).exists(timeout=3):
            raise Exception(f"未找到文本: {text}")

    def verify_toast(self, text, timeout=5.0):
        msg = self.d.toast.get_message(float(timeout), 3, "default")
        if not msg or text not in msg:
            raise Exception(f"未捕获到包含 '{text}' 的 Toast")

    def swipe_search(self, max_retries=5, direction="up", **selector):
        for _ in range(int(max_retries)):
            if self._get_obj(**selector).exists:
                return True
            self.d.swipe_ext(direction)
            time.sleep(0.5)
        raise Exception("滑动查找超时")