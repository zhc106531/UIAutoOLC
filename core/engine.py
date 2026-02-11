import os
import time
import json
import subprocess
import traceback
from datetime import datetime
# 修复：使用相对导入获取同级目录下的 actions
from .actions import AtomicActions
# 修复：从根目录导入 models
from models import Element


class OLCEngine:
    """
    OLC 执行引擎
    负责管理测试生命周期：录屏、步骤分发、日志收集。
    """

    def __init__(self, driver, recordings_dir):
        self.d = driver
        self.actions = AtomicActions(driver)
        self.recordings_dir = recordings_dir
        self.logs = []

    def log(self, msg):
        """日志记录方法，会被 app.py 重定向"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.logs.append(f"[{timestamp}] {msg}")

    def execute_case(self, case_model):
        """解析并运行 TestCase 模型中的步骤序列"""
        steps = json.loads(case_model.steps_json)
        self.log(f"▶️ 开始执行流程: {case_model.name}")

        # 录屏配置
        video_name = f"{case_model.name}_{int(time.time())}.mp4"
        local_path = os.path.join(self.recordings_dir, video_name)
        remote_path = f"/sdcard/olc_auto_temp.mp4"
        adb_proc = None

        try:
            # 1. 启动 ADB 原生录制
            cmd = ["adb", "-s", self.d.serial, "shell", "screenrecord", remote_path]
            adb_proc = subprocess.Popen(cmd)
            self.log("⏺ [引擎] 视频录制已开启")

            # 2. 遍历并执行步骤
            for idx, step in enumerate(steps):
                action = step.get('action')
                el_id = step.get('element_id')
                val = step.get('value', '')

                selector = {}
                target_desc = "系统/坐标"
                if el_id:
                    # 在引擎运行时动态查询元素最新定位
                    el = Element.query.get(el_id)
                    if el:
                        selector[el.loc_type] = el.loc_value
                        target_desc = f"元素 [{el.name}]"

                self.log(f"步骤 {idx + 1}: {action} -> {target_desc} ({val})")

                # 动作逻辑分发
                if action == 'click':
                    self.actions.click(**selector)
                elif action == 'click_if_exists':
                    self.actions.click_if_exists(**selector)
                elif action == 'input':
                    self.actions.input_text(val, **selector)
                elif action == 'swipe':
                    self.actions.swipe(val)
                elif action == 'wait':
                    self.actions.wait(val)
                elif action == 'launch':
                    self.actions.launch_app(val)
                elif action == 'stop':
                    self.actions.stop_app(val)
                elif action == 'press_key':
                    self.actions.press_key(val)
                elif action == 'assert_text':
                    self.actions.assert_text(val)
                elif action == 'verify_toast':
                    self.actions.verify_toast(val)
                elif action == 'swipe_search':
                    self.actions.swipe_search(val, "up", **selector)
                elif action == 'click_coords':
                    x, y = val.replace('，', ',').split(',')
                    self.actions.click_coords(x, y)
                elif action == 'click_percent':
                    x_p, y_p = val.replace('，', ',').split(',')
                    self.actions.click_percent(x_p, y_p)

            self.log(f"✅ 用例 '{case_model.name}' 执行成功")
            return True, None

        except Exception:
            err_stack = traceback.format_exc()
            self.log(f"❌ 执行失败")
            return False, err_stack

        finally:
            # 3. 停止录制并回收视频
            if adb_proc:
                subprocess.run(["adb", "-s", self.d.serial, "shell", "pkill", "-2", "screenrecord"])
                time.sleep(2)  # 等待写入
                subprocess.run(["adb", "-s", self.d.serial, "pull", remote_path, local_path])
                subprocess.run(["adb", "-s", self.d.serial, "shell", "rm", remote_path])
                self.log(f"💾 运行录像已保存: {video_name}")