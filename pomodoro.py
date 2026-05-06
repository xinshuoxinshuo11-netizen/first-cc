"""
🍅 桌面番茄钟 - Desktop Pomodoro Timer
使用 Python tkinter 构建的简洁美观的番茄钟桌面应用。

功能:
  - 25 分钟专注计时 / 5 分钟短休息 / 15 分钟长休息
  - 圆形进度环显示剩余时间
  - 自动轮换: 完成 4 个番茄后进入长休息
  - 声音提醒 + 弹窗通知
  - 今日完成统计
  - 自定义各阶段时长
"""

# ─── 标准库导入 ──────────────────────────────────────────────────────────────

import tkinter as tk                # Python GUI 库
from tkinter import ttk, messagebox # ttk: 主题组件, messagebox: 对话框
import time                         # time.time() 用于精确计时
import threading                    # 后台线程播放声音，不阻塞 UI
import winsound                     # Windows 系统蜂鸣音
import json                         # 读写 JSON 配置文件/统计文件
import os                           # 文件路径拼接、文件存在判断
from datetime import datetime       # 获取当前日期用于今日统计


# ─── 文件路径常量 ──────────────────────────────────────────────────────────

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(BASE_DIR, "pomodoro_config.json")  # 配置文件
STATS_FILE = os.path.join(BASE_DIR, "pomodoro_stats.json")    # 统计文件

DEFAULT_CONFIG = {
    "pomodoro": 25,             # 专注时长（分钟）
    "short_break": 5,           # 短休息时长（分钟）
    "long_break": 15,           # 长休息时长（分钟）
    "long_break_interval": 4,   # 每完成 N 个番茄后进入长休息
    "always_on_top": False,     # 窗口是否置顶
}

# ─── 配色方案（来自参考图片：暖色米白 + 深紫/酒红调） ──────────────────────
# 背景色
BG_COLOR = "#F0F0DC"         # 暖色米白主背景
CARD_BG = "#E4E4C8"          # 略深米色（框架/环背景）
# 文字色
TEXT_DARK = "#321428"        # 深紫色（主文字）
TEXT_MED = "#6E5A5A"         # 暖灰紫（次级文字）
TEXT_LIGHT = "#BEBEAA"       # 浅灰（占位文字）
# 按钮色
BTN_PRIMARY_BG = "#321428"   # 主按钮背景（深紫）
BTN_PRIMARY_FG = "#FFFFFF"   # 主按钮文字
BTN_PRIMARY_HOVER = "#503C46" # 主按钮悬停
BTN_SEC_BG = "#D8D8C0"       # 次要按钮背景
BTN_SEC_FG = "#321428"       # 次要按钮文字
BTN_SEC_HOVER = "#C8C8B0"   # 次要按钮悬停
# 进度环色
RING_BG = "#D8D8C0"          # 进度环背景灰色

# 三种模式对应的颜色主题（accent = 进度环颜色，fg = 数字颜色）
COLORS = {
    "pomodoro":    {"bg": BG_COLOR, "fg": TEXT_DARK, "accent": "#321428", "light": "#503C46"},
    "short_break": {"bg": BG_COLOR, "fg": TEXT_DARK, "accent": "#6E5A5A", "light": "#968C82"},
    "long_break":  {"bg": BG_COLOR, "fg": TEXT_DARK, "accent": "#462832", "light": "#786464"},
}


# ═══════════════════════════════════════════════════════════════════════════════
#  ConfigManager — 配置文件读写管理
# ═══════════════════════════════════════════════════════════════════════════════

class ConfigManager:
    """
    负责 pomodoro_config.json 的读取、写入和内存缓存。
    - 初始化时自动从 JSON 文件加载，合并到默认配置中
    - 每次 set() 后立即写回磁盘，确保持久化
    - get() 回退到默认值，防止配置项缺失
    """

    def __init__(self):
        # 用默认配置初始化，然后从文件加载覆盖
        self.data = DEFAULT_CONFIG.copy()
        self.load()

    def load(self):
        """从 JSON 文件加载配置，存在则合并到 self.data 中"""
        try:
            with open(CONFIG_FILE, "r") as f:
                saved = json.load(f)
                self.data.update(saved)
        except (FileNotFoundError, json.JSONDecodeError):
            pass  # 文件不存在或损坏时使用默认值

    def save(self):
        """将当前配置写回 JSON 文件"""
        try:
            with open(CONFIG_FILE, "w") as f:
                json.dump(self.data, f, indent=2)
        except Exception:
            pass

    def get(self, key):
        """读取配置项，若不存在则返回 DEFAULT_CONFIG 中的默认值"""
        return self.data.get(key, DEFAULT_CONFIG.get(key))

    def set(self, key, value):
        """设置配置项并立即保存到文件"""
        self.data[key] = value
        self.save()


# ═══════════════════════════════════════════════════════════════════════════════
#  PomodoroApp — 番茄钟主应用
# ═══════════════════════════════════════════════════════════════════════════════

class PomodoroApp:
    """
    番茄钟核心类，管理 GUI 界面、计时器状态、用户交互。

    状态流转:
      闲置 → 运行 → 暂停 → 运行 → ... → 归零 → 完成事件 → 自动切换模式
    """

    def __init__(self, root):
        """
        初始化应用:
        1. 读取配置
        2. 设置窗口属性（大小、位置、背景色）
        3. 初始化所有状态变量
        4. 构建 UI 组件
        5. 注册键盘快捷键
        6. 绑定窗口关闭事件
        """
        self.root = root
        self.config = ConfigManager()

        # ── 窗口基础设置 ──
        self.root.title("🍅 番茄钟")
        self.root.minsize(360, 500)          # 最小窗口尺寸
        self.root.geometry("400x580")         # 默认窗口尺寸
        self.root.configure(bg=COLORS["pomodoro"]["bg"])

        # 将窗口居中显示在屏幕上
        self.center_window()

        # ── 状态变量 ──
        self.mode = "pomodoro"                # 当前模式: pomodoro | short_break | long_break
        self.time_remaining = self.config.get("pomodoro") * 60   # 剩余秒数
        self.is_running = False               # 计时器正在运行
        self.is_paused = False                # 计时器已暂停
        self.pomodoro_count = 0              # 本轮（距上次长休息）完成的番茄数
        self.session_count = 0               # 当日总番茄数
        self.timer_job = None                # tk.after() 返回的定时任务 ID，用于取消
        self.start_time = None               # 最近一次开始/继续的时间戳
        self.elapsed_before_pause = 0.0      # 暂停前已流逝的秒数，用于暂停/继续的精确计时

        # ── 构建 UI ──
        self.setup_styles()
        self.build_ui()
        self.update_display()

        # ── 键盘快捷键绑定 ──
        self.root.bind("<space>", lambda e: self.toggle_timer())   # Space: 开始/暂停
        self.root.bind("<r>", lambda e: self.reset_timer())         # R: 重置
        self.root.bind("<Escape>", lambda e: self.root.quit())      # Esc: 退出

        # ── 窗口置顶 ──
        self.root.attributes("-topmost", self.config.get("always_on_top"))

        # ── 窗口关闭事件（确认对话框） ──
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ── 窗口工具 ─────────────────────────────────────────────────────────────

    def center_window(self):
        """将窗口居中于屏幕中央"""
        self.root.update_idletasks()          # 刷新布局以获取实际宽高
        w, h = self.root.winfo_width(), self.root.winfo_height()
        sw = self.root.winfo_screenwidth()    # 屏幕宽度
        sh = self.root.winfo_screenheight()   # 屏幕高度
        x = (sw - w) // 2
        y = (sh - h) // 2
        self.root.geometry(f"+{x}+{y}")

    # ── UI 构建 ──────────────────────────────────────────────────────────────

    def setup_styles(self):
        """
        配置 ttk 组件的样式主题。
        使用 "clam" 主题作为基础，自定义模式按钮和控制按钮的外观。
        """
        style = ttk.Style()
        style.theme_use("clam")

        # 模式切换按钮（专注/短休/长休）
        style.configure("Mode.TButton", font=("Segoe UI", 10), padding=6, relief="flat")
        style.map("Mode.TButton",
                  background=[("selected", BTN_PRIMARY_BG), ("!selected", BTN_SEC_BG)],
                  foreground=[("selected", BTN_PRIMARY_FG), ("!selected", BTN_SEC_FG)])

        # 控制按钮（开始/暂停/重置）
        style.configure("Control.TButton", font=("Segoe UI", 11, "bold"), padding=(20, 10))
        style.map("Control.TButton",
                  background=[("active", BTN_PRIMARY_HOVER)])

    def build_ui(self):
        """
        搭建完整的用户界面，从上到下依次为:
          1. 顶部: 模式切换按钮（专注/短休/长休）
          2. 中部: Canvas 计时器显示（数字 + 进度环）
          3. 中下部: 会话计数器标签
          4. 控制区: 开始/暂停 + 重置按钮
          5. 统计区: 今日完成数据
          6. 底部: 设置按钮 + 置顶复选框 + 快捷键提示
        """
        # ── 1. 顶部：模式切换按钮 ──
        top_frame = tk.Frame(self.root, bg=COLORS["pomodoro"]["bg"])
        top_frame.pack(fill="x", padx=20, pady=(20, 0))

        mode_btn_bg = BTN_SEC_BG
        mode_btn_fg = BTN_SEC_FG
        mode_btn_hover_bg = "#D0D0B8"
        mode_btn_hover_fg = TEXT_DARK
        self.mode_btns = {}
        # 依次创建三个模式按钮，都用 lambda 绑定对应的模式名
        for mode, label in [("pomodoro", "🍅 专注"), ("short_break", "☕ 短休"), ("long_break", "🌙 长休")]:
            btn = tk.Button(
                top_frame,
                text=label,
                font=("Microsoft YaHei UI", 10),
                bg=mode_btn_bg,
                fg=mode_btn_fg,
                activebackground=mode_btn_hover_bg,
                activeforeground=mode_btn_hover_fg,
                relief="flat",               # 扁平风格无边框
                bd=0,
                padx=14,
                pady=6,
                cursor="hand2",
                command=lambda m=mode: self.switch_mode(m),
            )
            btn.pack(side="left", padx=(0, 6))
            self.mode_btns[mode] = btn

        # ── 2. 计时器显示：Canvas 绘制数字 + 圆形进度环 ──
        self.canvas = tk.Canvas(self.root, width=260, height=260, bg=COLORS["pomodoro"]["bg"],
                                highlightthickness=0)
        self.canvas.pack(pady=(20, 10))

        # 中央大数字（如 "25:00"）
        self.canvas_text = self.canvas.create_text(
            130, 140, text="25:00", font=("Segoe UI", 52, "bold"),
            fill=TEXT_DARK, anchor="center"
        )
        # 数字下方的模式标签（"专注时间" / "短休息" / "长休息"）
        self.canvas_label = self.canvas.create_text(
            130, 185, text="专注时间", font=("Microsoft YaHei UI", 12),
            fill=TEXT_MED, anchor="center"
        )
        # 进度环背景（固定圆环）
        self.bg_arc = self.canvas.create_oval(15, 15, 245, 245, outline=RING_BG,
                                              width=6)
        # 进度环前景（彩色弧形，从 90°=12 点方向开始，每次 tick 仅更新角度）
        self.fg_arc = self.canvas.create_arc(15, 15, 245, 245, start=90, style="arc", width=6)

        # ── 3. 会话计数器 ──
        self.session_var = tk.StringVar(value="第 0 个番茄")
        session_label = tk.Label(
            self.root, textvariable=self.session_var,
            font=("Microsoft YaHei UI", 12), bg=COLORS["pomodoro"]["bg"],
            fg=TEXT_MED,
        )
        session_label.pack(pady=(0, 10))

        # ── 4. 控制按钮：开始/暂停 + 重置 ──
        ctrl_frame = tk.Frame(self.root, bg=COLORS["pomodoro"]["bg"])
        ctrl_frame.pack(pady=(5, 15))

        self.start_btn = tk.Button(
            ctrl_frame, text="▶ 开始", font=("Microsoft YaHei UI", 13, "bold"),
            bg=BTN_PRIMARY_BG, fg=BTN_PRIMARY_FG, activebackground=BTN_PRIMARY_HOVER,
            activeforeground=BTN_PRIMARY_FG, relief="flat", bd=0,
            padx=30, pady=8, cursor="hand2",
            command=self.toggle_timer,
        )
        self.start_btn.pack(side="left", padx=5)

        self.reset_btn = tk.Button(
            ctrl_frame, text="↺ 重置", font=("Microsoft YaHei UI", 11),
            bg=BTN_PRIMARY_BG, fg=BTN_PRIMARY_FG, activebackground=BTN_PRIMARY_HOVER,
            activeforeground=BTN_PRIMARY_FG, relief="flat", bd=0,
            padx=20, pady=8, cursor="hand2",
            command=self.reset_timer,
        )
        self.reset_btn.pack(side="left", padx=5)

        # ── 5. 今日统计 ──
        stats_frame = tk.Frame(self.root, bg=COLORS["pomodoro"]["bg"])
        stats_frame.pack(pady=(10, 0))

        self.stats_var = tk.StringVar(value="今日完成: 0 个番茄  •  今日专注: 0 分钟")
        stats_label = tk.Label(
            stats_frame, textvariable=self.stats_var,
            font=("Microsoft YaHei UI", 10), bg=COLORS["pomodoro"]["bg"],
            fg=TEXT_MED,
        )
        stats_label.pack()

        # ── 6. 底部：设置 + 置顶 + 快捷键提示 ──
        bottom_frame = tk.Frame(self.root, bg=COLORS["pomodoro"]["bg"])
        bottom_frame.pack(fill="x", padx=20, pady=(15, 15), side="bottom")

        # 设置按钮
        settings_btn = tk.Button(
            bottom_frame, text="⚙ 设置", font=("Microsoft YaHei UI", 9),
            bg=BTN_SEC_BG, fg=BTN_SEC_FG, activebackground=BTN_SEC_HOVER,
            activeforeground=TEXT_DARK, relief="flat", bd=0,
            padx=12, pady=4, cursor="hand2",
            command=self.open_settings,
        )
        settings_btn.pack(side="left")

        # 置顶复选框
        self.topmost_var = tk.BooleanVar(value=self.config.get("always_on_top"))
        topmost_cb = tk.Checkbutton(
            bottom_frame, text="置顶", variable=self.topmost_var,
            font=("Microsoft YaHei UI", 9), bg=COLORS["pomodoro"]["bg"],
            fg=TEXT_MED, selectcolor=BTN_SEC_BG, activebackground=COLORS["pomodoro"]["bg"],
            activeforeground=TEXT_DARK, cursor="hand2",
            command=self.toggle_topmost,
        )
        topmost_cb.pack(side="right")

        # 底部快捷键操作提示
        hint_label = tk.Label(
            bottom_frame, text="Space: 开始/暂停  |  R: 重置",
            font=("Microsoft YaHei UI", 8), bg=COLORS["pomodoro"]["bg"],
            fg=TEXT_LIGHT,
        )
        hint_label.pack(side="bottom", pady=(15, 0))

    # ── 模式切换 ─────────────────────────────────────────────────────────────

    def switch_mode(self, mode):
        """
        切换到指定模式（专注/短休/长休）。
        仅在计时器停止或暂停时允许切换。
        切换时重置 time_remaining 为新模式对应时长。
        """
        # 如果计时器正在倒计时（非暂停状态），禁止切换
        if self.is_running and not self.is_paused:
            return
        # 取消进行中的定时任务
        self.is_running = False
        self.is_paused = False
        self._cancel_timer()
        self.elapsed_before_pause = 0.0

        self.mode = mode
        duration = self.config.get(mode)          # 从配置读取分钟数
        self.time_remaining = duration * 60       # 转为秒
        self.update_ui_theme()                    # 切换主题色
        self.update_display()
        self.start_btn.config(text="▶ 开始")
        self.update_mode_buttons()

    def update_mode_buttons(self):
        """
        高亮当前选中的模式按钮，置灰其他按钮。
        通过修改背景色和文字色实现选中/未选中状态。
        """
        for mode, btn in self.mode_btns.items():
            if mode == self.mode:
                btn.config(bg=BTN_PRIMARY_BG, fg=BTN_PRIMARY_FG)
            else:
                btn.config(bg=BTN_SEC_BG, fg=BTN_SEC_FG)

    # ── 主题 ─────────────────────────────────────────────────────────────────

    def update_ui_theme(self):
        """根据当前模式切换全局背景色"""
        colors = COLORS[self.mode]
        self.root.configure(bg=colors["bg"])
        for widget in self.root.winfo_children():
            try:
                if isinstance(widget, tk.Frame):
                    widget.configure(bg=colors["bg"])
            except Exception:
                pass
        self.canvas.configure(bg=colors["bg"])

    # ── 计时器控制 ───────────────────────────────────────────────────────────

    def _cancel_timer(self):
        """取消正在进行的定时任务（如果有）"""
        if self.timer_job:
            self.root.after_cancel(self.timer_job)
            self.timer_job = None

    def toggle_timer(self):
        """
        开始/暂停切换：
        - 停止时 → 开始
        - 运行时 → 暂停
        """
        if not self.is_running:
            self.start_timer()
        else:
            self.pause_timer()

    def start_timer(self):
        """
        启动计时器：
        1. 标记运行状态
        2. 记录当前时间戳
        3. 调用 tick() 开始递归循环
        """
        self.is_running = True
        self.is_paused = False
        self.start_btn.config(text="⏸ 暂停")
        self.start_time = time.time()   # 记录起点，tick() 中计算差值
        self.tick()

    def pause_timer(self):
        """
        暂停计时器：
        - 累加已流逝时间到 elapsed_before_pause
        - 取消待执行的 tick()
        - 恢复时 start_timer() 用新的 start_time + elapsed_before_pause 计算
        """
        self.is_running = False
        self.is_paused = True
        self.elapsed_before_pause += time.time() - self.start_time
        self._cancel_timer()
        self.start_btn.config(text="▶ 继续")

    def reset_timer(self):
        """
        重置计时器到当前模式的初始时长：
        1. 停止所有计时任务
        2. 重置暂停累计时间
        3. 将 time_remaining 恢复为配置值
        4. 刷新显示
        """
        self.is_running = False
        self.is_paused = False
        self._cancel_timer()
        self.elapsed_before_pause = 0.0
        duration = self.config.get(self.mode)
        self.time_remaining = duration * 60
        self.update_display()
        self.start_btn.config(text="▶ 开始")

    # ── 计时循环 ─────────────────────────────────────────────────────────────

    def tick(self):
        """
        计时器的核心循环，通过 tk.after() 每 200ms 递归调用自身。

        计时原理:
          - 用 elapsed_before_pause + (当前时间 - start_time) 计算总已流逝秒数
          - 用总时长 - 已流逝 = 剩余时间
          - 这种方式的优点: 不受定时器调度延迟影响，始终保持精确

        为什么不直接用 time_remaining -= 1 每秒减 1？
          因为 tk.after() 不保证精确间隔，累积误差会越来越大。
        """
        if not self.is_running:
            return

        # 计算总已流逝时间 = 暂停前累计 + 本次恢复后的耗时
        elapsed = self.elapsed_before_pause + (time.time() - self.start_time)
        total = self.config.get(self.mode) * 60
        self.time_remaining = max(0, total - int(elapsed))

        self.update_display(total)

        # 归零 → 触发完成事件
        if self.time_remaining <= 0:
            self.timer_complete()
            return

        # 200ms 后再次调用 tick（比 1 秒更新一次更流畅）
        self.timer_job = self.root.after(200, self.tick)

    # ── 计时完成 ─────────────────────────────────────────────────────────────

    def timer_complete(self):
        """
        计时归零时触发:
        1. 标记停止
        2. 播放声音（后台线程）
        3. 弹窗通知
        4. 更新统计数据
        5. 自动切换到下一个模式（专注→休息 或 休息→专注）
        """
        self.is_running = False
        self.start_btn.config(text="▶ 开始")

        # 声音提醒
        self.play_alarm()

        # 弹窗通知
        self.show_notification()

        # 只有完成的是"专注"，才累加番茄计数
        if self.mode == "pomodoro":
            self.pomodoro_count += 1
            self.session_count += 1
            self.save_stats()                   # 写入 pomodoro_stats.json

        # 更新显示
        self.session_var.set(f"第 {self.session_count} 个番茄")
        self.update_stats_display()

        # 自动切换: 专注完成 → 进入休息; 休息完成 → 进入专注
        if self.mode == "pomodoro":
            # 番茄数达到间隔值 → 长休息，否则短休息
            if self.pomodoro_count % self.config.get("long_break_interval") == 0:
                self.switch_mode("long_break")
            else:
                self.switch_mode("short_break")
        else:
            self.switch_mode("pomodoro")

    # ── 提醒功能 ─────────────────────────────────────────────────────────────

    def play_alarm(self):
        """
        播放蜂鸣提醒音:
        - 用 winsound.Beep() 发出 880Hz 的短促声音
        - 重复 3 次，每次间隔 0.15 秒
        - 在新线程中执行，避免阻塞 UI
        """
        def _play():
            for _ in range(3):
                try:
                    winsound.Beep(880, 300)     # 频率 880Hz，持续 300ms
                    time.sleep(0.15)
                except Exception:
                    break
        threading.Thread(target=_play, daemon=True).start()

    def show_notification(self):
        """
        弹出一个通知子窗口:
        - 包含 emoji 图标 + 提示文字
        - 自动居中于主窗口
        - 5 秒后自动关闭，也可点击"知道了"立即关闭
        - 窗口置顶确保用户能看到
        """
        mode_names = {
            "pomodoro": "专注时间结束！🎉",
            "short_break": "休息结束，继续加油！💪",
            "long_break": "长休息结束，继续加油！💪",
        }
        title = mode_names.get(self.mode, "时间到！")

        notif = tk.Toplevel(self.root)
        notif.title("🍅 番茄钟")
        notif.geometry("320x180")
        notif.configure(bg=BG_COLOR)
        notif.resizable(False, False)

        # 通知窗口居中于主窗口
        x = self.root.winfo_x() + (self.root.winfo_width() - 320) // 2
        y = self.root.winfo_y() + (self.root.winfo_height() - 180) // 2
        notif.geometry(f"+{x}+{y}")

        notif.attributes("-topmost", True)

        # 图标
        tk.Label(
            notif, text="⏰", font=("Segoe UI", 40),
            bg=BG_COLOR, fg=TEXT_DARK,
        ).pack(pady=(20, 5))

        # 文字
        tk.Label(
            notif, text=title, font=("Microsoft YaHei UI", 14, "bold"),
            bg=BG_COLOR, fg=TEXT_DARK,
        ).pack(pady=(0, 10))

        # 关闭按钮
        tk.Button(
            notif, text="知道了", font=("Microsoft YaHei UI", 11),
            bg=BTN_PRIMARY_BG, fg=BTN_PRIMARY_FG, activebackground=BTN_PRIMARY_HOVER,
            activeforeground=BTN_PRIMARY_FG, relief="flat", bd=0,
            padx=25, pady=5, cursor="hand2",
            command=notif.destroy,
        ).pack(pady=(5, 0))

        # 5 秒后自动关闭（先确认窗口还存在）
        notif.after(5000, lambda: notif.destroy() if notif.winfo_exists() else None)

    # ── 显示更新 ─────────────────────────────────────────────────────────────

    def update_display(self, total=None):
        """
        更新界面所有显示元素:
        1. Canvas 上的大号倒计时数字
        2. 数字下方的模式标签文字
        3. Canvas 上的圆形进度环
        4. 窗口标题栏（显示剩余时间和状态符号）

        total 参数由 tick() 传入，避免重复调用 config.get()
        """
        # 格式化为 MM:SS
        minutes = self.time_remaining // 60
        seconds = self.time_remaining % 60
        time_str = f"{minutes:02d}:{seconds:02d}"
        self.canvas.itemconfig(self.canvas_text, text=time_str)

        # 模式标签
        labels = {
            "pomodoro": "专注时间",
            "short_break": "短休息",
            "long_break": "长休息",
        }
        self.canvas.itemconfig(self.canvas_label, text=labels.get(self.mode, ""))

        # 进度环（传入 total 避免重复查询配置）
        if total is None:
            total = self.config.get(self.mode) * 60
        self.draw_progress(self.time_remaining, total)

        # 窗口标题: ▶ 12:34 - 🍅 番茄钟
        status = "▶ " if self.is_running else "⏸ " if self.is_paused else ""
        self.root.title(f"{status}{time_str} - 🍅 番茄钟")

    # ── 进度环绘制 ───────────────────────────────────────────────────────────

    def draw_progress(self, remaining, total):
        """
        在 Canvas 上更新圆形进度环:
        - 背景圆环已在 build_ui 中创建（灰色），无需重复绘制
        - 只更新前景弧形的扫掠角度和颜色

        tkinter Canvas create_arc 的角度说明:
          - 0° = 3 点钟方向
          - 90° = 12 点钟方向（顶部）
          - extent 为负值 = 顺时针方向
        """
        if total <= 0:
            return

        ratio = remaining / total               # 剩余比例（0.0 ~ 1.0）
        colors = COLORS[self.mode]
        sweep = ratio * 360                     # 扫掠角度
        extent = -sweep                         # 负值 = 顺时针

        # 只更新前景弧形的角度和颜色，不重建 Canvas 对象
        self.canvas.itemconfig(self.fg_arc, extent=extent, outline=colors["accent"])

    # ── 统计 ─────────────────────────────────────────────────────────────────

    def save_stats(self):
        """
        将完成的番茄写入 pomodoro_stats.json:
        - 按日期 key 分组: {"2026-05-06": {"count": 3, "minutes": 75}}
        - "count" 为当日完成的番茄数
        - "minutes" 为专注总分钟数
        """
        today = datetime.now().strftime("%Y-%m-%d")
        try:
            with open(STATS_FILE, "r") as f:
                stats = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            stats = {}

        if today not in stats:
            stats[today] = {"count": 0, "minutes": 0}
        stats[today]["count"] += 1
        stats[today]["minutes"] += self.config.get("pomodoro")

        try:
            with open(STATS_FILE, "w") as f:
                json.dump(stats, f, indent=2)
        except Exception:
            pass

    def update_stats_display(self):
        """从统计文件读取今日数据并更新界面显示"""
        today = datetime.now().strftime("%Y-%m-%d")
        today_count = 0
        today_minutes = 0
        try:
            with open(STATS_FILE, "r") as f:
                stats = json.load(f)
            if today in stats:
                today_count = stats[today]["count"]
                today_minutes = stats[today]["minutes"]
        except (FileNotFoundError, json.JSONDecodeError):
            pass
        self.session_var.set(f"第 {self.session_count} 个番茄")
        self.stats_var.set(f"今日完成: {today_count} 个番茄  •  今日专注: {today_minutes} 分钟")

    # ── 设置窗口 ─────────────────────────────────────────────────────────────

    def open_settings(self):
        """
        打开设置对话框（Toplevel 子窗口）:
        - 可调整专注/短休/长休的时长
        - 输入为整数分钟，自动校验合法性
        - 保存后立即生效，重置当前计时为新的时长
        - 窗口模态，禁止操作主窗口
        """
        win = tk.Toplevel(self.root)
        win.title("⚙ 设置")
        win.geometry("350x280")
        win.configure(bg=BG_COLOR)
        win.resizable(False, False)

        # 居中于主窗口
        x = self.root.winfo_x() + (self.root.winfo_width() - 350) // 2
        y = self.root.winfo_y() + (self.root.winfo_height() - 280) // 2
        win.geometry(f"+{x}+{y}")

        win.attributes("-topmost", True)
        win.transient(self.root)    # 设置为临时窗口，关联到主窗口
        win.grab_set()              # 模态化：阻止操作其他窗口

        # 三个输入字段
        fields = [
            ("pomodoro", "专注时长（分钟）:", 25),
            ("short_break", "短休息时长（分钟）:", 5),
            ("long_break", "长休息时长（分钟）:", 15),
        ]

        entries = {}
        for i, (key, label, default) in enumerate(fields):
            # 字段标签
            tk.Label(win, text=label, font=("Microsoft YaHei UI", 10),
                     bg=BG_COLOR, fg=TEXT_DARK).grid(row=i, column=0,
                                                       sticky="w", padx=20, pady=(15, 0))
            # 输入框
            var = tk.StringVar(value=str(self.config.get(key)))
            entry = tk.Entry(win, textvariable=var, font=("Segoe UI", 11),
                             width=8, justify="center",
                             bg=CARD_BG, fg=TEXT_DARK, relief="flat", bd=4)
            entry.grid(row=i, column=1, padx=(10, 20), pady=(15, 0))
            entries[key] = var

        # ── 保存按钮（修复: 用 grid 替代 pack，与上方输入框统一布局） ──
        def save_settings():
            """验证输入并保存设置"""
            try:
                for key, var in entries.items():
                    val = int(var.get())
                    if val < 1:
                        raise ValueError
                    self.config.set(key, val)
                # 如果计时器未运行，立即刷新显示
                if not self.is_running:
                    duration = self.config.get(self.mode)
                    self.time_remaining = duration * 60
                    self.update_display()
                win.destroy()
                self.update_stats_display()
            except ValueError:
                messagebox.showerror("错误", "请输入有效的正整数！")

        # 保存按钮 — 用 grid 布局，与上面的 Label/Entry 保持一致
        save_btn = tk.Button(win, text="💾 保存", font=("Microsoft YaHei UI", 11, "bold"),
                             bg=BTN_PRIMARY_BG, fg=BTN_PRIMARY_FG, activebackground=BTN_PRIMARY_HOVER,
                             activeforeground=BTN_PRIMARY_FG, relief="flat", bd=0,
                             padx=25, pady=6, cursor="hand2",
                             command=save_settings)
        save_btn.grid(row=len(fields), column=0, columnspan=2, pady=(25, 0))

    # ── 置顶切换 ─────────────────────────────────────────────────────────────

    def toggle_topmost(self):
        """
        切换窗口置顶状态，并保存到配置。
        """
        val = self.topmost_var.get()
        self.root.attributes("-topmost", val)
        self.config.set("always_on_top", val)

    # ── 关闭确认 ─────────────────────────────────────────────────────────────

    def on_close(self):
        """
        窗口关闭时的确认处理:
        - 如果计时器正在运行，弹出确认对话框，防止误关闭
        - 确认后才真正销毁窗口
        """
        if self.is_running:
            result = messagebox.askyesno("提示", "计时器正在运行，确定要退出吗？")
            if not result:
                return
        self.root.destroy()


# ═══════════════════════════════════════════════════════════════════════════════
#  程序入口
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    """
    直接运行此文件时:
    1. 创建 tkinter 根窗口
    2. 实例化 PomodoroApp
    3. 启动主事件循环（阻塞，直到窗口关闭）
    """
    root = tk.Tk()
    app = PomodoroApp(root)
    app.root.mainloop()
