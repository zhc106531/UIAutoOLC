import os
import json
import threading
import traceback
import uiautomator2 as u2
from flask import Flask, jsonify, request, render_template_string, send_from_directory
from models import db, Page, Element, TestCase
from core.engine import OLCEngine

# ---------------------------------------------------------
# 1. 项目环境与数据库配置
# ---------------------------------------------------------
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
RECORDINGS_DIR = os.path.join(PROJECT_ROOT, "recordings")
DATA_DIR = os.path.join(PROJECT_ROOT, "data")

# 确保必要的物理目录存在
for d in [RECORDINGS_DIR, DATA_DIR]:
    if not os.path.exists(d):
        os.makedirs(d)

app = Flask(__name__)
# 数据库存储在项目根目录下的 data 文件夹中
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{os.path.join(DATA_DIR, "platform.db")}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# 绑定数据库插件
db.init_app(app)

# 运行时全局状态（日志、执行标记）
runtime_state = {
    "is_running": False,
    "logs": ["Open Platform 控制台已准备就绪..."],
    "current_case_name": ""
}


# ---------------------------------------------------------
# 2. 异步执行驱动线程
# ---------------------------------------------------------
def run_case_async(case_id):
    """
    在独立线程中启动执行引擎，避免阻塞 Flask 主进程
    """
    global runtime_state
    with app.app_context():
        case = TestCase.query.get(case_id)
        if not case: return

        try:
            runtime_state["is_running"] = True
            runtime_state["current_case_name"] = case.name
            runtime_state["logs"] = [f"🚀 引擎启动: 准备执行用例 [{case.name}]"]

            # 连接本地 ADB 设备
            driver = u2.connect()
            # 初始化解析引擎并注入录屏路径
            engine = OLCEngine(driver, RECORDINGS_DIR)

            # 将引擎内部的详细日志实时同步到 Web 端 runtime_state
            def web_logger_bridge(msg):
                runtime_state["logs"].append(msg)

            engine.log = web_logger_bridge

            # 开始解析 JSON 步骤并执行动作
            engine.execute_case(case)

        except Exception:
            runtime_state["logs"].append(f"❌ 引擎执行异常:\n{traceback.format_exc()}")
        finally:
            runtime_state["is_running"] = False


# ---------------------------------------------------------
# 3. 后端 API 路由
# ---------------------------------------------------------

@app.route('/')
def index():
    """主页面渲染"""
    return render_template_string(HTML_TEMPLATE)


# --- 资产管理 API (页面) ---
@app.route('/api/pages', methods=['GET', 'POST'])
def handle_pages():
    if request.method == 'POST':
        db.session.add(Page(name=request.json['name']))
        db.session.commit()
    return jsonify([{"id": p.id, "name": p.name} for p in Page.query.all()])


@app.route('/api/pages/<int:pid>', methods=['DELETE'])
def delete_page(pid):
    page = Page.query.get(pid)
    if page:
        db.session.delete(page)
        db.session.commit()
    return jsonify({"msg": "deleted"})


# --- 资产管理 API (元素) ---
@app.route('/api/elements/<int:pid>', methods=['GET', 'POST'])
def handle_elements(pid):
    if request.method == 'POST':
        d = request.json
        db.session.add(Element(
            page_id=pid, name=d['name'],
            loc_type=d['loc_type'], loc_value=d['loc_value']
        ))
        db.session.commit()
    els = Element.query.filter_by(page_id=pid).all()
    return jsonify([{"id": e.id, "name": e.name, "loc_type": e.loc_type, "loc_value": e.loc_value} for e in els])


# --- 用例编排 API ---
@app.route('/api/cases', methods=['GET', 'POST'])
def handle_cases():
    if request.method == 'POST':
        d = request.json
        db.session.add(TestCase(name=d['name'], steps_json=json.dumps(d.get('steps', []))))
        db.session.commit()
    cases = TestCase.query.all()
    return jsonify([{"id": c.id, "name": c.name, "steps": json.loads(c.steps_json)} for c in cases])


@app.route('/api/cases/<int:cid>/steps', methods=['POST'])
def sync_steps(cid):
    case = TestCase.query.get(cid)
    case.steps_json = json.dumps(request.json['steps'])
    db.session.commit()
    return jsonify({"msg": "Steps updated"})


# --- 执行与状态 API ---
@app.route('/api/run/<int:cid>', methods=['POST'])
def run_trigger(cid):
    if runtime_state["is_running"]:
        return jsonify({"error": "Engine is busy"}), 400
    threading.Thread(target=run_case_async, args=(cid,)).start()
    return jsonify({"msg": "Process started"})


@app.route('/api/status')
def get_status():
    return jsonify(runtime_state)


# ---------------------------------------------------------
# 4. 前端 UI (集成 Vue 3 + Tailwind CSS)
# ---------------------------------------------------------
HTML_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>UIAuto4k OpenPlatform</title>
    <meta charset="utf-8">
    <script src="https://cdn.tailwindcss.com"></script>
    <script src="https://unpkg.com/vue@3/dist/vue.global.js"></script>
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;700;900&display=swap');
        body { font-family: 'Inter', sans-serif; background-color: #f1f5f9; }
        .scrollbar-hide::-webkit-scrollbar { display: none; }
    </style>
</head>
<body>
    {% raw %}
    <div id="app" class="flex h-screen overflow-hidden text-slate-800">
        <!-- Sidebar Navigation -->
        <aside class="w-64 bg-slate-900 text-white flex flex-col shadow-2xl z-30">
            <div class="p-8 border-b border-slate-800 flex items-center gap-3">
                <div class="w-10 h-10 bg-blue-600 rounded-2xl flex items-center justify-center font-black text-xl shadow-lg shadow-blue-500/20">4K</div>
                <h1 class="text-xl font-black italic tracking-tighter text-blue-400">OLC PRO</h1>
            </div>
            <nav class="flex-1 p-4 space-y-2 mt-4">
                <div @click="view = 'pages'" :class="view === 'pages' ? 'bg-blue-600 shadow-xl text-white' : 'text-slate-400 hover:bg-slate-800 hover:text-white'" class="p-4 rounded-2xl cursor-pointer transition-all font-bold flex items-center gap-4">
                    <span>📑</span> 页面资产库
                </div>
                <div @click="view = 'cases'" :class="view === 'cases' ? 'bg-blue-600 shadow-xl text-white' : 'text-slate-400 hover:bg-slate-800 hover:text-white'" class="p-4 rounded-2xl cursor-pointer transition-all font-bold flex items-center gap-4">
                    <span>🎬</span> 可视化编排
                </div>
            </nav>
            <div class="p-6 border-t border-slate-800 bg-slate-950/40 text-[10px] text-slate-500 font-bold uppercase tracking-widest text-center">
                System Connected
            </div>
        </aside>

        <!-- Main Content Area -->
        <main class="flex-1 flex flex-col overflow-hidden relative">
            <header class="h-20 bg-white border-b border-slate-200 flex items-center justify-between px-10 z-20">
                <h2 class="text-lg font-black text-slate-800 uppercase tracking-widest">{{ view }} Dashboard</h2>
                <div v-if="status.is_running" class="bg-blue-50 text-blue-600 px-5 py-2 rounded-full text-[10px] font-black animate-pulse flex items-center gap-3 border border-blue-100 uppercase">
                    <span class="w-2 h-2 bg-blue-600 rounded-full animate-ping"></span>
                    Running: {{ status.current_case_name }}
                </div>
            </header>

            <!-- Asset Management: Pages & Elements -->
            <div v-if="view === 'pages'" class="flex-1 flex p-8 gap-8 overflow-hidden">
                <div class="w-80 bg-white rounded-[2.5rem] shadow-sm border border-slate-200 flex flex-col overflow-hidden">
                    <div class="p-6 bg-slate-50/50 border-b flex justify-between items-center">
                        <span class="font-black text-slate-400 text-[10px] uppercase tracking-widest">Page Index</span>
                        <button @click="addPage" class="bg-blue-600 text-white w-6 h-6 rounded-full font-black text-xs shadow-lg hover:scale-110 transition-transform">+</button>
                    </div>
                    <div class="flex-1 overflow-y-auto">
                        <div v-for="p in pages" :key="p.id" @click="selectedPage = p" 
                             :class="selectedPage?.id === p.id ? 'bg-blue-50 text-blue-600 border-r-4 border-blue-600' : 'hover:bg-slate-50'"
                             class="p-6 cursor-pointer border-b border-slate-50 font-black transition-all group flex justify-between">
                            {{ p.name }}
                            <span @click.stop="delPage(p.id)" class="opacity-0 group-hover:opacity-100 text-red-300 hover:text-red-500 transition-opacity">✕</span>
                        </div>
                    </div>
                </div>

                <div class="flex-1 bg-white rounded-[2.5rem] shadow-sm border border-slate-200 flex flex-col overflow-hidden">
                    <div v-if="selectedPage" class="h-full flex flex-col">
                        <div class="p-8 border-b bg-slate-50/30 flex justify-between items-center">
                            <div>
                                <h3 class="text-2xl font-black text-slate-800">{{ selectedPage.name }}</h3>
                                <p class="text-xs text-slate-400 font-bold uppercase mt-1 tracking-wider">Registered UI Selectors</p>
                            </div>
                            <button @click="addElement" class="bg-slate-900 text-white px-8 py-3 rounded-2xl text-xs font-black shadow-xl hover:bg-black transition-all">新增元素对象</button>
                        </div>
                        <div class="flex-1 overflow-y-auto p-10 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6 scrollbar-hide">
                            <div v-for="e in elements" :key="e.id" class="p-6 bg-slate-50 rounded-3xl border border-slate-100 shadow-sm transition-all hover:shadow-md hover:border-blue-200">
                                <div class="text-[9px] font-black text-blue-500 bg-blue-50 px-2 py-1 rounded inline-block mb-3 uppercase tracking-widest">{{ e.loc_type }}</div>
                                <div class="text-lg font-black text-slate-800 mb-2 truncate">{{ e.name }}</div>
                                <code class="text-[10px] text-slate-400 mt-2 block truncate font-mono bg-white p-2 rounded-xl border border-dashed border-slate-200">{{ e.loc_value }}</code>
                            </div>
                        </div>
                    </div>
                    <div v-else class="flex-1 flex flex-col items-center justify-center text-slate-200 uppercase font-black tracking-widest italic text-xl opacity-30">
                        请在左侧选择一个页面以管理其中的元素
                    </div>
                </div>
            </div>

            <!-- Case Builder: Low-Code Flow Editor -->
            <div v-if="view === 'cases'" class="flex-1 flex p-8 gap-8 overflow-hidden">
                <div class="w-80 bg-white rounded-[2.5rem] shadow-sm border border-slate-200 flex flex-col overflow-hidden">
                    <div class="p-6 bg-slate-50/50 border-b flex justify-between items-center">
                        <span class="font-black text-slate-400 text-[10px] uppercase tracking-widest">TestCase List</span>
                        <button @click="addCase" class="bg-blue-600 text-white w-6 h-6 rounded-full font-black text-xs shadow-lg">+</button>
                    </div>
                    <div class="flex-1 overflow-y-auto">
                        <div v-for="c in cases" :key="c.id" @click="selectCase(c)" 
                             :class="activeCase?.id === c.id ? 'bg-blue-50 text-blue-600 border-r-4 border-blue-600' : 'hover:bg-slate-50'"
                             class="p-6 cursor-pointer border-b border-slate-50 font-black transition-all">{{ c.name }}</div>
                    </div>
                </div>

                <div class="flex-1 flex flex-col gap-6 overflow-hidden">
                    <div v-if="activeCase" class="flex-1 bg-white rounded-[2.5rem] shadow-sm border border-slate-200 flex flex-col overflow-hidden">
                        <div class="px-10 py-8 bg-slate-50/50 border-b flex justify-between items-center">
                            <div>
                                <h3 class="text-2xl font-black text-slate-800">{{ activeCase.name }}</h3>
                                <p class="text-[10px] text-slate-400 font-black uppercase mt-1 tracking-widest">Logic Flow Orchestrator</p>
                            </div>
                            <div class="flex gap-4">
                                <button @click="saveSteps" class="bg-white border border-slate-200 text-slate-500 px-6 py-3 rounded-2xl text-[10px] font-black uppercase tracking-widest hover:bg-slate-50 transition-all">保存更改</button>
                                <button @click="runActiveCase" :disabled="status.is_running" 
                                        :class="status.is_running ? 'bg-slate-100 text-slate-300' : 'bg-blue-600 text-white shadow-xl active:scale-95 shadow-blue-200'"
                                        class="px-10 py-3 rounded-2xl text-[10px] font-black uppercase tracking-widest transition-all">
                                    启动运行
                                </button>
                            </div>
                        </div>

                        <div class="flex-1 overflow-y-auto p-10 space-y-4 scrollbar-hide">
                            <div v-for="(step, idx) in activeSteps" :key="idx" class="flex items-center gap-4 group">
                                <div class="w-8 h-8 rounded-full bg-slate-100 flex items-center justify-center text-[10px] font-black text-slate-400">#{{ idx+1 }}</div>
                                <div class="flex-1 bg-slate-50 rounded-2xl p-4 border border-slate-100 flex items-center gap-4 hover:border-blue-200 transition-all">
                                    <select v-model="step.action" class="bg-white rounded-xl px-3 py-2 text-xs font-black outline-none shadow-sm border-none">
                                        <option value="launch">启动应用 (包名)</option>
                                        <option value="stop">停止应用 (包名)</option>
                                        <option value="click">点击对象</option>
                                        <option value="click_if_exists">存在即点击</option>
                                        <option value="input">录入文本</option>
                                        <option value="wait">强制休眠 (秒)</option>
                                        <option value="swipe">方向滑动 (u/d/l/r)</option>
                                        <option value="swipe_search">滑动查找 (次数)</option>
                                        <option value="press_key">按键 (HOME/BACK)</option>
                                        <option value="click_coords">坐标点击 (x,y)</option>
                                        <option value="click_percent">百分比点击 (x,y)</option>
                                        <option value="assert_text">断言: 文本存在</option>
                                        <option value="verify_toast">断言: Toast消息</option>
                                    </select>

                                    <select v-if="['click', 'click_if_exists', 'input', 'swipe_search'].includes(step.action)" v-model="step.element_id" class="bg-white rounded-xl px-3 py-2 text-xs font-black flex-1 outline-none shadow-sm border-none">
                                        <option :value="null">-- 选择目标元素对象 --</option>
                                        <optgroup v-for="pg in pagesWithElements" :label="pg.name">
                                            <option v-for="el in pg.els" :value="el.id">{{ el.name }}</option>
                                        </optgroup>
                                    </select>

                                    <input v-model="step.value" placeholder="参数值..." class="bg-white rounded-xl px-4 py-2 text-xs font-black w-48 shadow-sm outline-none border-none">
                                    <button @click="activeSteps.splice(idx, 1)" class="text-red-300 hover:text-red-500 font-black p-2 transition-colors">✕</button>
                                </div>
                            </div>
                            <button @click="activeSteps.push({action:'click', element_id:null, value:''})" class="w-full py-5 border-2 border-dashed border-slate-200 rounded-3xl text-slate-300 font-black text-[10px] uppercase hover:border-blue-200 hover:text-blue-400 transition-all">+ 添加下一个动作</button>
                        </div>
                    </div>

                    <!-- Runtime Terminal Logs -->
                    <div class="h-64 bg-slate-900 rounded-[2.5rem] shadow-2xl flex flex-col overflow-hidden border border-slate-800">
                        <div class="px-8 py-5 border-b border-slate-800 flex justify-between items-center bg-slate-950/40">
                            <span class="text-[10px] font-black text-slate-500 uppercase tracking-widest flex items-center gap-3">
                                <span class="w-2 h-2 bg-emerald-500 rounded-full shadow-[0_0_10px_rgba(16,185,129,0.5)] animate-pulse"></span> Runtime Console
                            </span>
                            <button @click="status.logs = []" class="text-slate-600 hover:text-white text-[10px] font-black uppercase tracking-tight">Clear Log</button>
                        </div>
                        <div class="flex-1 p-8 font-mono text-[11px] text-emerald-400 space-y-1.5 overflow-y-auto scrollbar-hide" ref="logBox">
                            <div v-for="(log, i) in status.logs" :key="i" class="leading-relaxed border-l-2 border-slate-800 pl-6">{{ log }}</div>
                        </div>
                    </div>
                </div>
            </div>
        </main>
    </div>
    {% endraw %}

    <script>
        const { createApp, ref, onMounted, watch } = Vue;
        createApp({
            setup() {
                const view = ref('pages');
                const pages = ref([]);
                const selectedPage = ref(null);
                const elements = ref([]);
                const cases = ref([]);
                const activeCase = ref(null);
                const activeSteps = ref([]);
                const pagesWithElements = ref([]);
                const status = ref({ is_running: false, logs: [], current_case_name: '' });
                const logBox = ref(null);

                const fetchAssets = async () => {
                    const res = await fetch('/api/pages');
                    pages.value = await res.json();

                    const cache = [];
                    for(let p of pages.value) {
                        const eres = await fetch(`/api/elements/${p.id}`);
                        const els = await eres.json();
                        cache.push({id: p.id, name: p.name, els});
                    }
                    pagesWithElements.value = cache;
                };

                const fetchElements = async (pid) => {
                    const res = await fetch(`/api/elements/${pid}`);
                    elements.value = await res.json();
                };

                const fetchCases = async () => {
                    const res = await fetch('/api/cases');
                    cases.value = await res.json();
                };

                const fetchStatus = async () => {
                    try {
                        const res = await fetch('/api/status');
                        status.value = await res.json();
                    } catch (e) {}
                };

                const addPage = async () => {
                    const n = prompt("设置页面逻辑标识 (如: 登录页):");
                    if(n) { await fetch('/api/pages', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({name:n})}); fetchAssets(); }
                };

                const delPage = async (id) => {
                    if(confirm("确定删除该页面及其控件库吗？")) {
                        await fetch(`/api/pages/${id}`, {method:'DELETE'});
                        fetchAssets();
                    }
                };

                const addElement = async () => {
                    const n = prompt("元素逻辑名称 (如: 确认按钮):");
                    const t = prompt("定位类型 (resourceId/text/xpath/description):", "resourceId");
                    const v = prompt("定位值 (Value):");
                    if(n && selectedPage.value) {
                        await fetch(`/api/elements/${selectedPage.value.id}`, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({name:n, loc_type:t, loc_value:v})});
                        fetchElements(selectedPage.value.id); fetchAssets();
                    }
                };

                const addCase = async () => {
                    const n = prompt("输入新用例标题:");
                    if(n) { await fetch('/api/cases', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({name:n, steps:[]})}); fetchCases(); }
                };

                const selectCase = (c) => { activeCase.value = c; activeSteps.value = [...c.steps]; };

                const saveSteps = async () => {
                    if(!activeCase.value) return;
                    await fetch(`/api/cases/${activeCase.value.id}/steps`, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({steps: activeSteps.value})});
                    fetchCases();
                    alert("工作流已成功同步至数据库");
                };

                const runActiveCase = async () => { 
                    if(!activeCase.value) return; 
                    await saveSteps(); 
                    await fetch(`/api/run/${activeCase.value.id}`, {method:'POST'}); 
                };

                watch(selectedPage, (p) => { if(p) fetchElements(p.id); });
                watch(() => status.value.logs.length, () => {
                    setTimeout(() => { if (logBox.value) logBox.value.scrollTop = logBox.value.scrollHeight; }, 50);
                });

                onMounted(() => { fetchAssets(); fetchCases(); setInterval(fetchStatus, 1500); });

                return { view, pages, selectedPage, elements, cases, activeCase, activeSteps, status, pagesWithElements, logBox, addPage, delPage, addElement, addCase, selectCase, saveSteps, runActiveCase };
            }
        }).mount('#app');
    </script>
</body>
</html>
"""

if __name__ == '__main__':
    # 启动时确保数据库已根据 models.py 创建表
    with app.app_context():
        db.create_all()

    print("\n" + "=" * 60)
    print(f"🚀 UIAuto4k OLC 开放平台已启动")
    print(f"🔗 本地管理入口: http://127.0.0.1:5000")
    print(f"📊 数据存储路径: {DATA_DIR}")
    print("=" * 60 + "\n")

    app.run(host='0.0.0.0', port=5000, debug=False)