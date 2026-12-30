# -*- coding: utf-8 -*-
import os
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
import sys
import json
import math
import time
import shutil
import hashlib
import random
import subprocess
import webbrowser
import urllib.request
import pygame

ASSETS = "assets"
USERS_FILE = "users.json"
SETTINGS_FILE = "settings.json"
TRASH_DIR = "trash"
FS_DIR = "fs"
FPS = 60

PALETTE = [
    (0, 0, 0), (255, 255, 255), (220, 50, 50), (50, 180, 60),
    (50, 100, 220), (240, 190, 40), (180, 60, 200), (100, 100, 100),
]

DEFAULT_SETTINGS = {
    "wallpaper": "file",
    "cursor_size": 28,
    "show_clock": True,
    "show_user": True,
    "theme": "dark",
    "sound": True,
    "language": "ru",
    "city": "Moscow",
    "autostart": [],
}


def clamp(v, a, b):
    return a if v < a else b if v > b else v


def ease_out_cubic(t):
    return 1 - (1 - t) ** 3


def ease_in_out(t):
    return t * t * (3 - 2 * t)


def lerp(a, b, t):
    return a + (b - a) * t


def lerp_color(c1, c2, t):
    return (
        int(lerp(c1[0], c2[0], t)),
        int(lerp(c1[1], c2[1], t)),
        int(lerp(c1[2], c2[2], t)),
    )


class Settings:
    def __init__(self, path):
        self.path = path
        self.data = dict(DEFAULT_SETTINGS)
        self.load()

    def load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                for k, v in loaded.items():
                    if k in self.data:
                        self.data[k] = v
            except Exception:
                pass

    def save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def get(self, k):
        return self.data.get(k, DEFAULT_SETTINGS.get(k))

    def set(self, k, v):
        self.data[k] = v
        self.save()


class UserStore:
    def __init__(self, path):
        self.path = path
        self.users = {}
        self.load()

    def load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    self.users = json.load(f)
            except Exception:
                self.users = {}

    def save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.users, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    @staticmethod
    def hash_pw(pw):
        return hashlib.sha256(pw.encode("utf-8")).hexdigest()

    def register(self, login, pw):
        if not login or not pw:
            return "Пустой логин или пароль"
        if login in self.users:
            return "Пользователь уже существует"
        self.users[login] = self.hash_pw(pw)
        self.save()
        return None

    def login(self, login, pw):
        if login not in self.users:
            return "Пользователь не найден"
        if self.users[login] != self.hash_pw(pw):
            return "Неверный пароль"
        return None

    def clear(self):
        self.users = {}
        self.save()


class TextCache:
    def __init__(self):
        self.cache = {}

    def render(self, font, text, color):
        key = (id(font), text, color)
        surf = self.cache.get(key)
        if surf is None:
            surf = font.render(text, True, color)
            if len(self.cache) > 3000:
                self.cache.clear()
            self.cache[key] = surf
        return surf


class Shell:
    def __init__(self):
        pygame.init()
        try:
            pygame.mixer.init()
        except Exception:
            pass
        info = pygame.display.Info()
        self.W = info.current_w
        self.H = info.current_h
        pygame.display.set_caption("PyWin Shell")
        self.screen = pygame.display.set_mode((self.W, self.H), pygame.FULLSCREEN)
        self.clock = pygame.time.Clock()
        pygame.mouse.set_visible(False)

        self.tc = TextCache()
        self.settings = Settings(SETTINGS_FILE)
        self.users = UserStore(USERS_FILE)
        for d in (TRASH_DIR, FS_DIR):
            if not os.path.isdir(d):
                try:
                    os.makedirs(d)
                except Exception:
                    pass

        self.font = pygame.font.SysFont("segoeui", 20)
        self.font_small = pygame.font.SysFont("segoeui", 15)
        self.font_tiny = pygame.font.SysFont("segoeui", 12)
        self.font_title = pygame.font.SysFont("segoeui", 28, bold=True)
        self.font_big = pygame.font.SysFont("segoeui", 46, bold=True)
        self.font_mono = pygame.font.SysFont("consolas", 16)
        self.font_mono_big = pygame.font.SysFont("consolas", 30, bold=True)

        self.click_snd = self.load_sound("click.wav")
        self.open_snd = self.load_sound("open.wav")

        self.cursor_img = self.load_image("cursor.png", alpha=True)
        if self.cursor_img:
            size = int(self.settings.get("cursor_size"))
            self.cursor_img = pygame.transform.smoothscale(self.cursor_img, (size, size))

        self.wallpaper_base = self.make_wallpaper()
        self.wallpaper = self.wallpaper_base.copy()
        self.vignette = self.make_vignette()
        self.stars = self.make_stars()
        self.grad_cache = {}
        self.win_shadow_cache = {}
        self.win_body_cache = {}
        self.fade_surface = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        self.clipboard = ""

        self.state = "boot"
        self.boot_t = 0.0
        self.boot_dur = 2.2
        self.shutdown_t = 0.0
        self.shutdown_dur = 1.6

        self.login_text = ""
        self.pw_text = ""
        self.active_field = "login"
        self.auth_mode = "login"
        self.auth_msg = ""
        self.auth_msg_color = (220, 80, 80)
        self.current_user = None

        self.start_open = False
        self.start_anim = 0.0
        self.start_btn_press = 0.0
        self.menu_rect = None
        self.start_search = ""
        self.start_search_active = False
        self.windows = []
        self.dragging = None
        self.drag_offset = (0, 0)

        self.run_dialog = False
        self.run_text = ""
        self.context_menu = None
        self.icon_press = {}
        self.icon_hover = {}
        self.notifications = []
        self.music_files = []
        self.music_idx = 0
        self.music_playing = False
        self.waves = []
        self.mouse_trail = []
        self.last_mouse = (0, 0)
        self.time_t = 0.0

        self.taskbar_h = 46
        self.start_btn = pygame.Rect(8, self.H - 40, 100, 34)

        self.apps = self.make_apps()
        self.desktop_icons = []
        self.layout_icons()
        self.cursor_size = int(self.settings.get("cursor_size"))
        self.running = True

    def make_apps(self):
        return [
            {"id": "files", "title": "Проводник", "color": (52, 120, 210), "glyph": "П"},
            {"id": "calculator", "title": "Калькулятор", "color": (86, 140, 60), "glyph": "+"},
            {"id": "notepad", "title": "Блокнот", "color": (220, 190, 60), "glyph": "Б"},
            {"id": "cmd", "title": "Терминал", "color": (30, 30, 34), "glyph": ">_"},
            {"id": "paint", "title": "Paint", "color": (200, 80, 140), "glyph": "Р"},
            {"id": "clock", "title": "Часы", "color": (80, 130, 180), "glyph": "Ч"},
            {"id": "settings", "title": "Параметры", "color": (90, 96, 110), "glyph": "С"},
            {"id": "about", "title": "О программе", "color": (120, 72, 160), "glyph": "i"},
            {"id": "music", "title": "Музыка", "color": (60, 140, 140), "glyph": "М"},
            {"id": "viewer", "title": "Просмотр", "color": (160, 100, 60), "glyph": "В"},
            {"id": "weather", "title": "Погода", "color": (70, 130, 200), "glyph": "П"},
            {"id": "browser", "title": "Браузер", "color": (50, 90, 160), "glyph": "Б"},
            {"id": "calc2", "title": "Инженерный", "color": (120, 120, 60), "glyph": "И"},
            {"id": "timer", "title": "Таймер", "color": (150, 90, 120), "glyph": "Т"},
            {"id": "calendar", "title": "Календарь", "color": (90, 120, 90), "glyph": "К"},
            {"id": "trash", "title": "Корзина", "color": (100, 100, 110), "glyph": "К"},
        ]

    def load_sound(self, name):
        path = os.path.join(ASSETS, name)
        if os.path.exists(path):
            try:
                return pygame.mixer.Sound(path)
            except Exception:
                return None
        return None

    def play(self, snd):
        if snd and self.settings.get("sound"):
            try:
                snd.play()
            except Exception:
                pass

    def load_image(self, name, alpha=False):
        path = os.path.join(ASSETS, name)
        if not os.path.exists(path):
            return None
        try:
            img = pygame.image.load(path)
            return img.convert_alpha() if alpha else img.convert()
        except Exception:
            return None

    def make_vignette(self):
        surf = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        cx, cy = self.W // 2, self.H // 2
        maxd = math.hypot(cx, cy)
        for y in range(0, self.H, 4):
            for x in range(0, self.W, 4):
                d = math.hypot(x - cx, y - cy) / maxd
                a = int(90 * (d ** 2))
                if a > 0:
                    pygame.draw.rect(surf, (0, 0, 0, a), (x, y, 4, 4))
        return surf

    def make_stars(self):
        rng = random.Random(7)
        stars = []
        for _ in range(140):
            stars.append({
                "x": rng.randint(0, self.W),
                "y": rng.randint(0, int(self.H * 0.55)),
                "r": rng.randint(1, 2),
                "phase": rng.random() * math.pi * 2,
                "speed": 1.5 + rng.random() * 2.0,
            })
        return stars

    def make_wallpaper(self):
        w, h = self.W, self.H
        img = self.load_image("wallpaper.png", alpha=False)
        if img:
            return pygame.transform.smoothscale(img, (w, h))
        img = self.load_image("wallpaper.jpg", alpha=False)
        if img:
            return pygame.transform.smoothscale(img, (w, h))
        kind = self.settings.get("wallpaper")
        if kind == "light":
            return self.gradient((w, h), (230, 236, 245), (190, 205, 225))
        if kind == "dark":
            return self.gradient((w, h), (20, 20, 24), (8, 8, 10))
        surf = pygame.Surface((w, h))
        for y in range(h):
            t = y / h
            r = int(12 + 32 * t)
            g = int(18 + 24 * t)
            b = int(48 + 70 * (1 - t * 0.6))
            pygame.draw.line(surf, (r, g, b), (0, y), (w, y))
        horizon = int(h * 0.78)
        pts = [(0, h)]
        for x in range(0, w + 1, 30):
            y = horizon + math.sin(x * 0.006) * 30 + math.sin(x * 0.018) * 12
            pts.append((x, int(y)))
        pts.append((w, h))
        pygame.draw.polygon(surf, (8, 10, 20), pts)
        return surf

    def rebuild_wallpaper(self):
        self.wallpaper_base = self.make_wallpaper()
        self.wallpaper = self.wallpaper_base.copy()

    def layout_icons(self):
        self.desktop_icons = []
        for i, app in enumerate(self.apps):
            col = i // 4
            row = i % 4
            x = 24 + col * 110
            y = 24 + row * 110
            self.desktop_icons.append({
                "app": app,
                "rect": pygame.Rect(x, y, 92, 92),
                "surface": self.make_desktop_icon(app),
            })

    def make_desktop_icon(self, app):
        surf = pygame.Surface((92, 92), pygame.SRCALPHA)
        pygame.draw.rect(surf, (40, 42, 48, 210), surf.get_rect(), border_radius=10)
        pygame.draw.rect(surf, (80, 84, 94), surf.get_rect(), 1, border_radius=10)
        icon_rect = pygame.Rect(16, 8, 60, 50)
        pygame.draw.rect(surf, app["color"], icon_rect, border_radius=8)
        pygame.draw.rect(surf, (240, 240, 240), icon_rect, 1, border_radius=8)
        glyph = self.tc.render(self.font_title, app["glyph"], (240, 240, 240))
        surf.blit(glyph, glyph.get_rect(center=icon_rect.center))
        name = self.tc.render(self.font_tiny, app["title"], (235, 235, 235))
        surf.blit(name, name.get_rect(center=(46, 78)))
        return surf

    def gradient(self, size, top, bottom):
        key = (size, top, bottom)
        surf = self.grad_cache.get(key)
        if surf:
            return surf
        surf = pygame.Surface(size)
        h = max(1, size[1] - 1)
        for y in range(size[1]):
            t = y / h
            c = (
                int(top[0] * (1 - t) + bottom[0] * t),
                int(top[1] * (1 - t) + bottom[1] * t),
                int(top[2] * (1 - t) + bottom[2] * t),
            )
            pygame.draw.line(surf, c, (0, y), (size[0], y))
        self.grad_cache[key] = surf
        return surf

    def win_body(self, win, w, h, active=True):
        key = (win["app"], w, h, win["color"], active)
        surf = self.win_body_cache.get(key)
        if surf:
            return surf
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(surf, (*win["color"], 255), surf.get_rect(), border_radius=12)
        title_col = (44, 46, 52) if active else (36, 38, 44)
        title_bar = pygame.Rect(0, 0, w, 38)
        pygame.draw.rect(surf, title_col, title_bar,
                         border_top_left_radius=12, border_top_right_radius=12)
        pygame.draw.line(surf, (70, 74, 84), (0, 38), (w, 38))
        t = self.tc.render(self.font, win["title"], (235, 235, 235) if active else (170, 170, 170))
        surf.blit(t, (14, 8))
        close = pygame.Rect(w - 42, 8, 26, 24)
        pygame.draw.rect(surf, (196, 48, 48), close, border_radius=6)
        pygame.draw.line(surf, (255, 255, 255), (close.x + 7, close.y + 7),
                         (close.right - 7, close.bottom - 7), 2)
        pygame.draw.line(surf, (255, 255, 255), (close.right - 7, close.y + 7),
                         (close.x + 7, close.bottom - 7), 2)
        minimize = pygame.Rect(w - 76, 8, 26, 24)
        pygame.draw.rect(surf, (80, 84, 94), minimize, border_radius=6)
        pygame.draw.line(surf, (230, 230, 230), (minimize.x + 7, minimize.centery),
                         (minimize.right - 7, minimize.centery), 2)
        content = pygame.Rect(2, 40, w - 4, h - 42)
        pygame.draw.rect(surf, (245, 246, 248), content,
                         border_bottom_left_radius=12, border_bottom_right_radius=12)
        if len(self.win_body_cache) > 80:
            self.win_body_cache.clear()
        self.win_body_cache[key] = surf
        return surf

    def win_shadow(self, w, h):
        key = (w, h)
        surf = self.win_shadow_cache.get(key)
        if surf:
            return surf
        surf = pygame.Surface((w + 40, h + 40), pygame.SRCALPHA)
        for i in range(3):
            a = 40 - i * 12
            pygame.draw.rect(surf, (0, 0, 0, a),
                             pygame.Rect(10 + i * 4, 10 + i * 4, w + 20 - i * 8, h + 20 - i * 8),
                             border_radius=16 - i * 2)
        if len(self.win_shadow_cache) > 80:
            self.win_shadow_cache.clear()
        self.win_shadow_cache[key] = surf
        return surf

    def make_state(self, app_id, rect):
        cw = rect.w - 4
        ch = rect.h - 42
        if app_id == "calculator":
            return {"display": "0", "prev": None, "op": None, "new": True, "focused": False}
        if app_id == "notepad":
            return {"text": "", "focused": False}
        if app_id == "cmd":
            return {
                "lines": ["PyWin Shell [Версия 1.4]", "Введите help.", ""],
                "input": "",
                "history": [],
                "cwd": "C:\\Users\\user",
                "focused": False,
            }
        if app_id == "files":
            return {
                "path": os.path.abspath("."),
                "entries": [],
                "selected": -1,
                "last_click_idx": -1,
                "last_click_time": 0,
                "focused": False,
                "search": "",
                "search_active": False,
            }
        if app_id == "paint":
            canvas = pygame.Surface((cw, ch - 30))
            canvas.fill((255, 255, 255))
            return {
                "canvas": canvas,
                "color": (0, 0, 0),
                "size": 4,
                "eraser": False,
                "drawing": False,
                "last": None,
                "focused": False,
            }
        if app_id == "clock":
            return {"focused": False, "sw_running": False, "sw_start": 0.0, "sw_elapsed": 0.0}
        if app_id == "settings":
            return {"focused": False, "msg": ""}
        if app_id == "music":
            return {"focused": False}
        if app_id == "viewer":
            return {"focused": False, "img_path": ""}
        if app_id == "weather":
            return {"focused": False, "city": self.settings.get("city"), "data": None, "msg": ""}
        if app_id == "browser":
            return {"focused": False, "url": "https://", "focused_field": False}
        if app_id == "calc2":
            return {"focused": False, "expr": "", "result": ""}
        if app_id == "timer":
            return {"focused": False, "running": False, "start": 0.0, "elapsed": 0.0, "target": 60}
        if app_id == "calendar":
            return {"focused": False, "month": time.localtime().tm_mon, "year": time.localtime().tm_year}
        if app_id == "trash":
            return {"focused": False}
        return {"focused": False}

    def open_app(self, app):
        offset = len(self.windows) * 26
        rect = pygame.Rect(
            (self.W - 660) // 2 + offset - 60,
            (self.H - 460) // 2 + offset - 60,
            660, 460,
        )
        win = {
            "app": app["id"],
            "title": app["title"],
            "rect": rect,
            "color": app["color"],
            "close": pygame.Rect(0, 0, 0, 0),
            "min": pygame.Rect(0, 0, 0, 0),
            "anim": 0.0,
            "closing": False,
            "minimized": False,
            "min_anim": 0.0,
            "state": self.make_state(app["id"], rect),
        }
        self.windows.append(win)
        self.focus_window(win)
        self.play(self.open_snd)
        if app["id"] == "files":
            self.files_load(win)
        if app["id"] == "music":
            self.music_scan()

    def focus_window(self, win):
        for w in self.windows:
            w["state"]["focused"] = False
        win["state"]["focused"] = True
        win["minimized"] = False
        win["min_anim"] = 0.0

    def notify(self, text):
        self.notifications.append({"text": text, "t": 0.0, "dur": 3.0})

    def draw_notifications(self, dt):
        for n in self.notifications[:]:
            n["t"] += dt
            if n["t"] >= n["dur"]:
                self.notifications.remove(n)
                continue
            slide = clamp(n["t"] / 0.25, 0.0, 1.0)
            slide = ease_out_cubic(slide)
            a = 1.0 if n["t"] < n["dur"] - 0.4 else clamp((n["dur"] - n["t"]) / 0.4, 0, 1)
            w, h = 340, 58
            idx = self.notifications.index(n)
            x = self.W - w - 16 + int(80 * (1 - slide))
            y = self.H - self.taskbar_h - 14 - (idx + 1) * (h + 10)
            surf = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.rect(surf, (36, 38, 44, int(238 * a)), surf.get_rect(), border_radius=10)
            pygame.draw.rect(surf, (90, 94, 104, int(255 * a)), surf.get_rect(), 1, border_radius=10)
            t = self.tc.render(self.font_small, n["text"], (235, 235, 235))
            surf.blit(t, (16, 14))
            prog = 1.0 - clamp(n["t"] / n["dur"], 0.0, 1.0)
            bar = pygame.Rect(10, h - 10, int((w - 20) * prog), 4)
            pygame.draw.rect(surf, (90, 140, 220, int(255 * a)), bar, border_radius=2)
            surf.set_alpha(int(255 * a))
            self.screen.blit(surf, (x, y))

    def draw_boot(self, dt):
        self.boot_t += dt
        self.screen.fill((0, 0, 0))
        cx, cy = self.W // 2, self.H // 2
        breathe = 1.0 + 0.03 * math.sin(self.boot_t * 3.0)
        txt = self.tc.render(self.font_big, "PYWIN SHELL", (240, 240, 240))
        tw, th = txt.get_size()
        sc = pygame.transform.smoothscale(txt, (int(tw * breathe), int(th * breathe)))
        self.screen.blit(sc, sc.get_rect(center=(cx, cy - 60)))
        angle = self.boot_t * 5.0
        for i in range(10):
            a = angle + i * math.pi / 5
            x = cx + math.cos(a) * 38
            y = cy + 60 + math.sin(a) * 38
            v = int(60 + 195 * ((i + 1) / 10))
            pygame.draw.circle(self.screen, (v, v, v), (int(x), int(y)), 4)
        progress = clamp(self.boot_t / self.boot_dur, 0.0, 1.0)
        progress = ease_in_out(progress)
        bar_w = min(420, self.W - 200)
        bar = pygame.Rect(cx - bar_w // 2, cy + 150, bar_w, 8)
        pygame.draw.rect(self.screen, (40, 40, 42), bar, border_radius=4)
        fill = pygame.Rect(bar.x, bar.y, int(bar.w * progress), bar.h)
        pygame.draw.rect(self.screen, (230, 230, 230), fill, border_radius=4)
        if fill.w > 0:
            shine_x = fill.x + (int(self.boot_t * 200) % max(1, fill.w))
            pygame.draw.rect(self.screen, (255, 255, 255),
                             pygame.Rect(shine_x, fill.y, 20, fill.h), border_radius=4)
        txt = self.tc.render(self.font_small, "Загрузка", (190, 190, 190))
        self.screen.blit(txt, txt.get_rect(center=(cx, cy + 180)))
        if self.boot_t >= self.boot_dur:
            self.state = "auth"

    def draw_shutdown(self, dt):
        self.shutdown_t += dt
        self.screen.fill((0, 0, 0))
        cx, cy = self.W // 2, self.H // 2
        p = clamp(self.shutdown_t / self.shutdown_dur, 0.0, 1.0)
        scale = 1.0 - 0.15 * ease_in_out(p)
        txt = self.tc.render(self.font_big, "PYWIN SHELL", (240, 240, 240))
        tw, th = txt.get_size()
        sc = pygame.transform.smoothscale(txt, (max(1, int(tw * scale)), max(1, int(th * scale))))
        self.screen.blit(sc, sc.get_rect(center=(cx, cy - 40)))
        t = self.tc.render(self.font_small, "Завершение работы…", (190, 190, 190))
        self.screen.blit(t, t.get_rect(center=(cx, cy + 40)))
        angle = self.shutdown_t * 6.0
        for i in range(8):
            a = angle + i * math.pi / 4
            x = cx + math.cos(a) * 28
            y = cy + 100 + math.sin(a) * 28
            v = int(80 + 175 * ((i + 1) / 8))
            pygame.draw.circle(self.screen, (v, v, v), (int(x), int(y)), 3)
        alpha = int(255 * (1 - ease_in_out(p)))
        self.fade_surface.fill((0, 0, 0, alpha))
        self.screen.blit(self.fade_surface, (0, 0))
        if self.shutdown_t >= self.shutdown_dur:
            self.running = False

    def draw_auth(self, dt):
        self.screen.blit(self.gradient((self.W, self.H), (18, 28, 48), (6, 8, 14)), (0, 0))
        card_w = min(420, self.W - 80)
        card_h = 360
        card = pygame.Rect((self.W - card_w) // 2, (self.H - card_h) // 2, card_w, card_h)
        shadow = pygame.Surface((card.w + 40, card.h + 40), pygame.SRCALPHA)
        pygame.draw.rect(shadow, (0, 0, 0, 100), shadow.get_rect(), border_radius=18)
        self.screen.blit(shadow, (card.x - 20, card.y - 16))
        pygame.draw.rect(self.screen, (32, 34, 40), card, border_radius=14)
        pygame.draw.rect(self.screen, (70, 74, 84), card, 1, border_radius=14)
        title = "Регистрация" if self.auth_mode == "register" else "Вход"
        t = self.tc.render(self.font_title, title, (235, 235, 235))
        self.screen.blit(t, (card.x + 28, card.y + 22))
        hint_text = "Нет аккаунта? Нажми Tab" if self.auth_mode == "login" else "Есть аккаунт? Нажми Tab"
        hint = self.tc.render(self.font_small, hint_text, (150, 154, 164))
        self.screen.blit(hint, (card.x + 28, card.y + 58))
        field_w = card.w - 56
        login_rect = pygame.Rect(card.x + 28, card.y + 100, field_w, 42)
        pw_rect = pygame.Rect(card.x + 28, card.y + 162, field_w, 42)
        for rect, label, value, field in (
            (login_rect, "Логин", self.login_text, "login"),
            (pw_rect, "Пароль", "*" * len(self.pw_text), "password"),
        ):
            pygame.draw.rect(self.screen, (22, 24, 28), rect, border_radius=8)
            border = (90, 140, 220) if self.active_field == field else (60, 64, 72)
            pygame.draw.rect(self.screen, border, rect, 1, border_radius=8)
            lbl = self.tc.render(self.font_small, label, (150, 154, 164))
            self.screen.blit(lbl, (rect.x + 12, rect.y - 18))
            val = self.tc.render(self.font, value, (235, 235, 235))
            self.screen.blit(val, (rect.x + 12, rect.y + 10))
        btn = pygame.Rect(card.x + 28, card.y + 230, field_w, 44)
        pygame.draw.rect(self.screen, (56, 120, 210), btn, border_radius=10)
        btn_txt = self.tc.render(self.font, "Войти" if self.auth_mode == "login" else "Создать аккаунт", (255, 255, 255))
        self.screen.blit(btn_txt, btn_txt.get_rect(center=btn.center))
        if self.auth_msg:
            msg = self.tc.render(self.font_small, self.auth_msg, self.auth_msg_color)
            self.screen.blit(msg, (card.x + 28, card.y + 288))

    def auth_submit(self):
        if self.auth_mode == "login":
            err = self.users.login(self.login_text, self.pw_text)
            if err:
                self.auth_msg = err
                self.auth_msg_color = (220, 80, 80)
            else:
                self.current_user = self.login_text
                self.state = "desktop"
                for a in self.settings.get("autostart"):
                    for app in self.apps:
                        if app["id"] == a:
                            self.open_app(app)
        else:
            err = self.users.register(self.login_text, self.pw_text)
            if err:
                self.auth_msg = err
                self.auth_msg_color = (220, 80, 80)
            else:
                self.auth_msg = "Аккаунт создан, войдите"
                self.auth_msg_color = (90, 200, 120)
                self.auth_mode = "login"
                self.pw_text = ""

    def update_wallpaper(self, dt):
        self.time_t += dt
        base = self.wallpaper_base
        if self.settings.get("wallpaper") in ("stars", "file"):
            self.wallpaper = base.copy()
            if self.settings.get("wallpaper") == "stars":
                for s in self.stars:
                    b = int(170 + 85 * math.sin(self.time_t * s["speed"] + s["phase"]))
                    b = clamp(b, 80, 255)
                    pygame.draw.circle(self.wallpaper, (b, b, 255), (s["x"], s["y"]), s["r"])
        self.screen.blit(self.wallpaper, (0, 0))
        self.screen.blit(self.vignette, (0, 0))

    def draw_desktop_icons(self, dt):
        mouse = pygame.mouse.get_pos()
        for item in self.desktop_icons:
            r = item["rect"]
            surf = item["surface"]
            hover = r.collidepoint(mouse)
            aid = item["app"]["id"]
            h = self.icon_hover.get(aid, 0.0)
            h += ((1.0 if hover else 0.0) - h) * min(1.0, dt * 12)
            self.icon_hover[aid] = h
            press = self.icon_press.get(aid, 0.0)
            if h > 0.01:
                glow = pygame.Surface((r.w + 16, r.h + 16), pygame.SRCALPHA)
                pygame.draw.rect(glow, (255, 255, 255, int(45 * h)), glow.get_rect(), border_radius=16)
                self.screen.blit(glow, (r.x - 8, r.y - 8))
            if press > 0.01:
                self.icon_press[aid] = max(0.0, press - dt * 5)
                scale = 1.0 - 0.08 * press
            else:
                scale = 1.0 + 0.03 * h
            w = int(r.w * scale)
            hh = int(r.h * scale)
            if scale != 1.0:
                sc = pygame.transform.smoothscale(surf, (w, hh))
                self.screen.blit(sc, (r.centerx - w // 2, r.centery - hh // 2))
            else:
                self.screen.blit(surf, r)

    def draw_window(self, win, dt):
        if win["minimized"]:
            win["min_anim"] = clamp(win["min_anim"] - dt * 6, 0.0, 1.0)
            if win["min_anim"] < 0.05:
                return
            a = win["min_anim"]
        else:
            win["min_anim"] = clamp(win["min_anim"] + dt * 6, 0.0, 1.0)
            a = win["min_anim"]
        anim = ease_out_cubic(clamp(win["anim"], 0.0, 1.0))
        r = win["rect"]
        scale = (0.92 + 0.08 * anim) * (0.7 + 0.3 * a)
        w = int(r.w * scale)
        h = int(r.h * scale)
        rr = pygame.Rect(r.centerx - w // 2, r.centery - h // 2, w, h)
        alpha = int(255 * anim * a)
        if alpha <= 0:
            return
        self.screen.blit(self.win_shadow(r.w, r.h), (r.x - 20, r.y - 15))
        active = win["state"].get("focused", False)
        body = self.win_body(win, r.w, r.h, active)
        if scale != 1.0 or alpha < 255:
            body = pygame.transform.smoothscale(body, (max(1, w), max(1, h)))
            body.set_alpha(alpha)
        self.screen.blit(body, (rr.x, rr.y))
        win["close"] = pygame.Rect(rr.x + w - 42, rr.y + 8, 26, 24)
        win["min"] = pygame.Rect(rr.x + w - 76, rr.y + 8, 26, 24)
        content_abs = pygame.Rect(rr.x + 2, rr.y + 40, w - 4, h - 42)
        if alpha < 250:
            return
        app = win["app"]
        if app == "calculator":
            self.draw_calculator(win, content_abs)
        elif app == "notepad":
            self.draw_notepad(win, content_abs)
        elif app == "cmd":
            self.draw_cmd(win, content_abs)
        elif app == "files":
            self.draw_files(win, content_abs)
        elif app == "paint":
            self.draw_paint(win, content_abs)
        elif app == "clock":
            self.draw_clock(win, content_abs)
        elif app == "settings":
            self.draw_settings(win, content_abs)
        elif app == "about":
            self.draw_about(win, content_abs)
        elif app == "music":
            self.draw_music(win, content_abs)
        elif app == "viewer":
            self.draw_viewer(win, content_abs)
        elif app == "weather":
            self.draw_weather(win, content_abs)
        elif app == "browser":
            self.draw_browser(win, content_abs)
        elif app == "calc2":
            self.draw_calc2(win, content_abs)
        elif app == "timer":
            self.draw_timer(win, content_abs)
        elif app == "calendar":
            self.draw_calendar(win, content_abs)
        elif app == "trash":
            self.draw_trash(win, content_abs)

    def calc_buttons_rects(self, content):
        disp_rect = pygame.Rect(content.x + 10, content.y + 10, content.w - 20, 60)
        gap = 6
        grid_x = content.x + 10
        grid_y = disp_rect.bottom + 10
        grid_w = content.w - 20
        grid_h = content.h - (disp_rect.h + 30)
        btn_w = (grid_w - 3 * gap) / 4
        btn_h = (grid_h - 4 * gap) / 5
        buttons = [
            ("C", 0, 0, 1), ("CE", 0, 1, 1), ("%", 0, 2, 1), ("/", 0, 3, 1),
            ("7", 1, 0, 1), ("8", 1, 1, 1), ("9", 1, 2, 1), ("*", 1, 3, 1),
            ("4", 2, 0, 1), ("5", 2, 1, 1), ("6", 2, 2, 1), ("-", 2, 3, 1),
            ("1", 3, 0, 1), ("2", 3, 1, 1), ("3", 3, 2, 1), ("+", 3, 3, 1),
            ("0", 4, 0, 2), (".", 4, 2, 1), ("=", 4, 3, 1),
        ]
        out = []
        for label, col, row, span in buttons:
            x = grid_x + col * (btn_w + gap)
            y = grid_y + row * (btn_h + gap)
            w = btn_w * span + gap * (span - 1)
            out.append((label, pygame.Rect(int(x), int(y), int(w), int(btn_h))))
        return disp_rect, out

    def draw_calculator(self, win, content):
        st = win["state"]
        disp_rect, buttons = self.calc_buttons_rects(content)
        pygame.draw.rect(self.screen, (250, 250, 250), disp_rect, border_radius=6)
        pygame.draw.rect(self.screen, (200, 200, 200), disp_rect, 1, border_radius=6)
        disp_txt = self.tc.render(self.font_mono_big, st["display"], (20, 20, 20))
        self.screen.blit(disp_txt, (disp_rect.right - disp_txt.get_width() - 12,
                                     disp_rect.centery - disp_txt.get_height() // 2))
        mouse = pygame.mouse.get_pos()
        for label, r in buttons:
            is_op = label in "+-*/="
            col_bg = (230, 230, 235) if not is_op else (220, 230, 250)
            if label == "C" or label == "CE":
                col_bg = (250, 220, 220)
            if r.collidepoint(mouse):
                col_bg = lerp_color(col_bg, (255, 255, 255), 0.35)
            pygame.draw.rect(self.screen, col_bg, r, border_radius=6)
            pygame.draw.rect(self.screen, (180, 180, 190), r, 1, border_radius=6)
            txt = self.tc.render(self.font_title, label, (20, 20, 20))
            self.screen.blit(txt, txt.get_rect(center=r.center))

    def calc_press(self, win, label):
        st = win["state"]
        if label == "C":
            st["display"] = "0"
            st["prev"] = None
            st["op"] = None
            st["new"] = True
        elif label == "CE":
            st["display"] = "0"
            st["new"] = True
        elif label == "%":
            try:
                st["display"] = str(float(st["display"]) / 100).rstrip("0").rstrip(".")
            except Exception:
                pass
        elif label in "+-*/":
            if st["op"] is not None and st["prev"] is not None and not st["new"]:
                self.calc_equals(win)
            st["prev"] = st["display"]
            st["op"] = label
            st["new"] = True
        elif label == "=":
            self.calc_equals(win)
        elif label == ".":
            if st["new"]:
                st["display"] = "0."
                st["new"] = False
            elif "." not in st["display"]:
                st["display"] += "."
        else:
            if st["new"]:
                st["display"] = label
                st["new"] = False
            else:
                if st["display"] == "0":
                    st["display"] = label
                else:
                    st["display"] += label

    def calc_equals(self, win):
        st = win["state"]
        if st["op"] is None or st["prev"] is None:
            return
        try:
            a = float(st["prev"])
            b = float(st["display"])
            if st["op"] == "+":
                res = a + b
            elif st["op"] == "-":
                res = a - b
            elif st["op"] == "*":
                res = a * b
            elif st["op"] == "/":
                res = a / b if b != 0 else None
            else:
                res = b
            if res is None:
                st["display"] = "Ошибка"
            else:
                if res == int(res):
                    st["display"] = str(int(res))
                else:
                    st["display"] = str(round(res, 8)).rstrip("0").rstrip(".")
            st["prev"] = None
            st["op"] = None
            st["new"] = True
        except Exception:
            st["display"] = "Ошибка"
            st["new"] = True

    def draw_notepad(self, win, content):
        st = win["state"]
        pygame.draw.rect(self.screen, (255, 255, 255), content)
        y = content.y + 8
        lines = st["text"].split("\n")
        for line in lines:
            surf = self.tc.render(self.font_mono, line, (20, 20, 20))
            self.screen.blit(surf, (content.x + 10, y))
            y += self.font_mono.get_height() + 2
            if y > content.bottom - 20:
                break
        if st.get("focused"):
            blink = (pygame.time.get_ticks() // 500) % 2 == 0
            if blink:
                last_line = lines[-1] if lines else ""
                w = self.font_mono.size(last_line)[0]
                cursor_y = content.y + 8 + (len(lines) - 1) * (self.font_mono.get_height() + 2)
                cursor_y = min(cursor_y, content.bottom - self.font_mono.get_height() - 8)
                pygame.draw.line(self.screen, (0, 0, 0),
                                 (content.x + 10 + w, cursor_y),
                                 (content.x + 10 + w, cursor_y + self.font_mono.get_height()), 2)

    def notepad_key(self, win, event):
        st = win["state"]
        ctrl = event.mod & pygame.KMOD_CTRL
        if ctrl and event.key == pygame.K_s:
            name = "note_" + time.strftime("%H%M%S") + ".txt"
            try:
                with open(name, "w", encoding="utf-8") as f:
                    f.write(st["text"])
                self.notify("Сохранено: " + name)
            except Exception as e:
                self.notify("Ошибка: " + str(e))
            return
        if ctrl and event.key == pygame.K_c:
            self.clipboard = st["text"]
            self.notify("Скопировано")
            return
        if ctrl and event.key == pygame.K_v:
            st["text"] += self.clipboard
            return
        if event.key == pygame.K_BACKSPACE:
            st["text"] = st["text"][:-1]
        elif event.key == pygame.K_RETURN:
            st["text"] += "\n"
        elif event.unicode and event.unicode.isprintable():
            st["text"] += event.unicode

    def draw_cmd(self, win, content):
        st = win["state"]
        pygame.draw.rect(self.screen, (12, 12, 14), content)
        line_h = self.font_mono.get_height() + 2
        y = content.y + 8
        visible_lines = max(1, (content.h - line_h - 16) // line_h)
        lines = st["lines"][-visible_lines:]
        for line in lines:
            txt = self.tc.render(self.font_mono, line, (220, 220, 220))
            self.screen.blit(txt, (content.x + 10, y))
            y += line_h
        prompt = st["cwd"] + "> " + st["input"]
        txt = self.tc.render(self.font_mono, prompt, (220, 220, 220))
        self.screen.blit(txt, (content.x + 10, y))
        if st.get("focused"):
            blink = (pygame.time.get_ticks() // 500) % 2 == 0
            if blink:
                w = self.font_mono.size(prompt)[0]
                pygame.draw.line(self.screen, (220, 220, 220),
                                 (content.x + 10 + w, y),
                                 (content.x + 10 + w, y + self.font_mono.get_height()), 2)

    def cmd_key(self, win, event):
        st = win["state"]
        if event.key == pygame.K_RETURN:
            cmd = st["input"].strip()
            st["lines"].append(st["cwd"] + "> " + st["input"])
            if cmd:
                st["history"].append(cmd)
            output, close_flag = self.exec_cmd(cmd, st)
            if close_flag:
                win["closing"] = True
                return
            if output:
                for l in output.split("\n"):
                    st["lines"].append(l)
            st["input"] = ""
            if len(st["lines"]) > 400:
                st["lines"] = st["lines"][-400:]
        elif event.key == pygame.K_BACKSPACE:
            st["input"] = st["input"][:-1]
        elif event.key == pygame.K_UP:
            if st["history"]:
                st["input"] = st["history"][-1]
        elif event.key == pygame.K_DOWN:
            st["input"] = ""
        elif event.unicode and event.unicode.isprintable():
            st["input"] += event.unicode

    def exec_cmd(self, cmd, st):
        parts = cmd.split()
        if not parts:
            return "", False
        c = parts[0].lower()
        if c == "help":
            return ("Доступно: help, echo, dir, cls, ver, whoami, date, start, "
                    "ipconfig, tasklist, ping, exit"), False
        if c == "echo":
            return " ".join(parts[1:]), False
        if c == "ver":
            return "PyWin Shell [Версия 1.4]", False
        if c == "whoami":
            return self.current_user or "гость", False
        if c == "date":
            return time.strftime("%Y-%m-%d %H:%M:%S"), False
        if c == "dir":
            try:
                files = os.listdir(".")
                return "  ".join(files[:30]) if files else "Папка пуста", False
            except Exception:
                return "Ошибка чтения папки", False
        if c == "cls":
            st["lines"] = []
            return "", False
        if c == "exit":
            return "", True
        if c == "start":
            if len(parts) < 2:
                return "Укажи путь: start C:\\path\\program.exe", False
            ok, msg = self.launch_program(" ".join(parts[1:]))
            return msg, False
        if c in ("ipconfig", "tasklist", "ping", "systeminfo", "vol"):
            try:
                r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=8)
                out = (r.stdout or "") + (r.stderr or "")
                return out[:4000] if out else "(нет вывода)", False
            except Exception as e:
                return "Ошибка: " + str(e), False
        return "'" + cmd + "' не является внутренней командой.", False

    def launch_program(self, path):
        path = path.strip().strip('"')
        if not os.path.exists(path):
            return False, "Файл не найден: " + path
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
            self.notify("Запущено: " + os.path.basename(path))
            return True, "Запущено: " + path
        except Exception as e:
            return False, "Ошибка запуска: " + str(e)

    def files_load(self, win):
        st = win["state"]
        q = st.get("search", "").lower()
        try:
            entries = [".."] + sorted(os.listdir(st["path"]))
        except Exception:
            entries = [".."]
        if q:
            entries = [".."] + [e for e in entries[1:] if q in e.lower()]
        st["entries"] = entries[:200]
        st["selected"] = -1

    def draw_files(self, win, content):
        st = win["state"]
        pygame.draw.rect(self.screen, (255, 255, 255), content)
        header = pygame.Rect(content.x, content.y, content.w, 28)
        pygame.draw.rect(self.screen, (230, 232, 236), header)
        pygame.draw.line(self.screen, (180, 184, 190), (header.x, header.bottom), (header.right, header.bottom))
        path_txt = self.tc.render(self.font_small, st["path"], (30, 30, 30))
        self.screen.blit(path_txt, (content.x + 10, content.y + 5))
        search_r = pygame.Rect(content.right - 210, content.y + 3, 200, 22)
        pygame.draw.rect(self.screen, (250, 250, 250), search_r, border_radius=4)
        pygame.draw.rect(self.screen, (180, 184, 190), search_r, 1, border_radius=4)
        s_txt = self.tc.render(self.font_small, st["search"] if st["search"] else "Поиск…", (150, 154, 164) if not st["search"] else (30, 30, 30))
        self.screen.blit(s_txt, (search_r.x + 6, search_r.y + 3))
        y = content.y + 34
        row_h = 22
        for i, entry in enumerate(st["entries"]):
            if y > content.bottom - row_h:
                break
            try:
                full = os.path.join(st["path"], entry)
                is_dir = os.path.isdir(full) or entry == ".."
            except Exception:
                is_dir = False
            color = (40, 80, 180) if is_dir else (30, 30, 30)
            if i == st["selected"]:
                pygame.draw.rect(self.screen, (210, 225, 250),
                                 pygame.Rect(content.x + 2, y - 1, content.w - 4, row_h))
            marker = "[П] " if is_dir else "[Ф] "
            txt = self.tc.render(self.font_small, marker + entry, color)
            self.screen.blit(txt, (content.x + 12, y))
            y += row_h

    def files_click(self, win, pos, content, button=1):
        st = win["state"]
        if pos[1] < content.y + 34:
            return
        idx = (pos[1] - (content.y + 34)) // 22
        if not (0 <= idx < len(st["entries"])):
            return
        entry = st["entries"][idx]
        full = os.path.join(st["path"], entry)
        if button == 3:
            if entry != "..":
                try:
                    if os.path.isfile(full):
                        os.remove(full)
                        self.notify("Удалено: " + entry)
                    elif os.path.isdir(full):
                        shutil.rmtree(full)
                        self.notify("Удалена папка: " + entry)
                    self.files_load(win)
                except Exception as e:
                    self.notify("Ошибка: " + str(e))
            return
        now = pygame.time.get_ticks()
        if idx == st["last_click_idx"] and now - st["last_click_time"] < 500:
            try:
                if entry == "..":
                    st["path"] = os.path.dirname(st["path"])
                    self.files_load(win)
                elif os.path.isdir(full):
                    st["path"] = full
                    self.files_load(win)
                else:
                    if full.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
                        viewer = None
                        for w in self.windows:
                            if w["app"] == "viewer":
                                viewer = w
                                break
                        if viewer is None:
                            a = [a for a in self.apps if a["id"] == "viewer"][0]
                            self.open_app(a)
                            for w in self.windows:
                                if w["app"] == "viewer":
                                    viewer = w
                                    break
                        if viewer is not None:
                            viewer["state"]["img_path"] = full
                    else:
                        self.launch_program(full)
            except Exception:
                pass
            st["last_click_idx"] = -1
            st["last_click_time"] = 0
        else:
            st["selected"] = idx
            st["last_click_idx"] = idx
            st["last_click_time"] = now

    def draw_paint(self, win, content):
        st = win["state"]
        pygame.draw.rect(self.screen, (255, 255, 255), content)
        pal_h = 30
        mouse = pygame.mouse.get_pos()
        for i, c in enumerate(PALETTE):
            r = pygame.Rect(content.x + i * 36 + 4, content.y + 3, 32, pal_h - 6)
            pygame.draw.rect(self.screen, c, r)
            border = (255, 0, 0) if c == st["color"] else (160, 160, 160)
            pygame.draw.rect(self.screen, border, r, 2 if c == st["color"] else 1)
        er = pygame.Rect(content.x + len(PALETTE) * 36 + 10, content.y + 3, 60, pal_h - 6)
        pygame.draw.rect(self.screen, (230, 230, 230), er, border_radius=4)
        et = self.tc.render(self.font_tiny, "Ластик", (30, 30, 30))
        self.screen.blit(et, et.get_rect(center=er.center))
        win["eraser_btn"] = er
        save_btn = pygame.Rect(er.right + 10, content.y + 3, 70, pal_h - 6)
        pygame.draw.rect(self.screen, (200, 230, 200), save_btn, border_radius=4)
        stxt = self.tc.render(self.font_tiny, "Сохранить", (30, 30, 30))
        self.screen.blit(stxt, stxt.get_rect(center=save_btn.center))
        win["save_btn"] = save_btn
        canvas_y = content.y + pal_h
        self.screen.blit(st["canvas"], (content.x, canvas_y))

    def paint_click(self, win, pos, content):
        st = win["state"]
        pal_h = 30
        if pos[1] < content.y + pal_h:
            idx = (pos[0] - content.x - 4) // 36
            if 0 <= idx < len(PALETTE):
                st["color"] = PALETTE[idx]
                st["eraser"] = False
                return
            if win.get("eraser_btn") and win["eraser_btn"].collidepoint(pos):
                st["eraser"] = True
                return
            if win.get("save_btn") and win["save_btn"].collidepoint(pos):
                name = "paint_" + time.strftime("%H%M%S") + ".png"
                try:
                    pygame.image.save(st["canvas"], name)
                    self.notify("Сохранено: " + name)
                except Exception as e:
                    self.notify("Ошибка: " + str(e))
                return
        st["drawing"] = True
        st["last"] = None

    def paint_draw(self, win, mouse_pos):
        st = win["state"]
        rect = win["rect"]
        content = pygame.Rect(rect.x + 2, rect.y + 40, rect.w - 4, rect.h - 42)
        pal_h = 30
        canvas_top = content.y + pal_h
        if mouse_pos[1] < canvas_top or mouse_pos[0] < content.x or mouse_pos[0] > content.right:
            st["last"] = None
            return
        pos = (mouse_pos[0] - content.x, mouse_pos[1] - canvas_top)
        if pos[0] < 0 or pos[1] < 0 or pos[0] >= st["canvas"].get_width() or pos[1] >= st["canvas"].get_height():
            st["last"] = None
            return
        col = (255, 255, 255) if st["eraser"] else st["color"]
        if st["last"] is None:
            st["last"] = pos
            pygame.draw.circle(st["canvas"], col, pos, max(1, st["size"] // 2))
        else:
            pygame.draw.line(st["canvas"], col, st["last"], pos, st["size"])
            pygame.draw.circle(st["canvas"], col, pos, max(1, st["size"] // 2))
            st["last"] = pos

    def draw_clock(self, win, content):
        st = win["state"]
        pygame.draw.rect(self.screen, (245, 246, 248), content)
        cx = content.centerx
        cy = content.centery - 20
        radius = min(content.w, content.h) // 2 - 60
        pygame.draw.circle(self.screen, (255, 255, 255), (cx, cy), radius)
        pygame.draw.circle(self.screen, (30, 30, 30), (cx, cy), radius, 3)
        for i in range(12):
            angle = i * math.pi / 6 - math.pi / 2
            x1 = cx + math.cos(angle) * (radius - 12)
            y1 = cy + math.sin(angle) * (radius - 12)
            x2 = cx + math.cos(angle) * (radius - 22)
            y2 = cy + math.sin(angle) * (radius - 22)
            pygame.draw.line(self.screen, (30, 30, 30), (x1, y1), (x2, y2), 3)
        t = time.localtime()
        h, m, s = t.tm_hour % 12, t.tm_min, t.tm_sec
        ah = (h + m / 60) * math.pi / 6 - math.pi / 2
        pygame.draw.line(self.screen, (30, 30, 30), (cx, cy),
                         (cx + math.cos(ah) * radius * 0.5, cy + math.sin(ah) * radius * 0.5), 5)
        am = (m + s / 60) * math.pi / 30 - math.pi / 2
        pygame.draw.line(self.screen, (30, 30, 30), (cx, cy),
                         (cx + math.cos(am) * radius * 0.7, cy + math.sin(am) * radius * 0.7), 3)
        asec = s * math.pi / 30 - math.pi / 2
        pygame.draw.line(self.screen, (220, 50, 50), (cx, cy),
                         (cx + math.cos(asec) * radius * 0.85, cy + math.sin(asec) * radius * 0.85), 2)
        pygame.draw.circle(self.screen, (30, 30, 30), (cx, cy), 5)
        time_txt = time.strftime("%H:%M:%S")
        tt = self.tc.render(self.font, time_txt, (30, 30, 30))
        self.screen.blit(tt, (content.centerx - tt.get_width() // 2, content.bottom - 90))
        if st["sw_running"]:
            elapsed = time.time() - st["sw_start"]
        else:
            elapsed = st["sw_elapsed"]
        sw = "%02d:%05.2f" % (int(elapsed) // 60, elapsed % 60)
        swt = self.tc.render(self.font_mono_big, sw, (20, 20, 20))
        self.screen.blit(swt, (content.centerx - swt.get_width() // 2, content.bottom - 66))
        btn = pygame.Rect(content.centerx - 70, content.bottom - 34, 140, 28)
        pygame.draw.rect(self.screen, (56, 120, 210) if not st["sw_running"] else (200, 60, 60), btn, border_radius=6)
        bt = self.tc.render(self.font_small, "Старт" if not st["sw_running"] else "Стоп", (255, 255, 255))
        self.screen.blit(bt, bt.get_rect(center=btn.center))
        win["sw_btn"] = btn

    def draw_settings(self, win, content):
        st = win["state"]
        pygame.draw.rect(self.screen, (245, 246, 248), content)
        y = content.y + 16
        title = self.tc.render(self.font_title, "Параметры", (20, 20, 20))
        self.screen.blit(title, (content.x + 20, y))
        y += 40
        lbl = self.tc.render(self.font_small, "Обои:", (60, 64, 72))
        self.screen.blit(lbl, (content.x + 20, y))
        for i, (key, name) in enumerate([("file", "Файл"), ("stars", "Звёзды"), ("dark", "Тёмные"), ("light", "Светлые")]):
            r = pygame.Rect(content.x + 120 + i * 100, y - 4, 90, 28)
            active = self.settings.get("wallpaper") == key
            pygame.draw.rect(self.screen, (56, 120, 210) if active else (220, 224, 230), r, border_radius=6)
            t = self.tc.render(self.font_small, name, (255, 255, 255) if active else (30, 30, 30))
            self.screen.blit(t, t.get_rect(center=r.center))
            win.setdefault("wp_btns", {})[key] = r
        y += 40
        lbl = self.tc.render(self.font_small, "Курсор:", (60, 64, 72))
        self.screen.blit(lbl, (content.x + 20, y))
        for i, size in enumerate([22, 28, 34, 42]):
            r = pygame.Rect(content.x + 120 + i * 80, y - 4, 70, 28)
            active = int(self.settings.get("cursor_size")) == size
            pygame.draw.rect(self.screen, (56, 120, 210) if active else (220, 224, 230), r, border_radius=6)
            t = self.tc.render(self.font_small, str(size), (255, 255, 255) if active else (30, 30, 30))
            self.screen.blit(t, t.get_rect(center=r.center))
            win.setdefault("cs_btns", {})[size] = r
        y += 40
        lbl = self.tc.render(self.font_small, "Звук:", (60, 64, 72))
        self.screen.blit(lbl, (content.x + 20, y))
        r = pygame.Rect(content.x + 120, y - 4, 80, 28)
        active = bool(self.settings.get("sound"))
        pygame.draw.rect(self.screen, (56, 120, 210) if active else (220, 224, 230), r, border_radius=6)
        t = self.tc.render(self.font_small, "Да" if active else "Нет", (255, 255, 255) if active else (30, 30, 30))
        self.screen.blit(t, t.get_rect(center=r.center))
        win["sound_btn"] = r
        y += 40
        lbl = self.tc.render(self.font_small, "Часы:", (60, 64, 72))
        self.screen.blit(lbl, (content.x + 20, y))
        r = pygame.Rect(content.x + 120, y - 4, 80, 28)
        active = bool(self.settings.get("show_clock"))
        pygame.draw.rect(self.screen, (56, 120, 210) if active else (220, 224, 230), r, border_radius=6)
        t = self.tc.render(self.font_small, "Да" if active else "Нет", (255, 255, 255) if active else (30, 30, 30))
        self.screen.blit(t, t.get_rect(center=r.center))
        win["clock_btn"] = r
        y += 40
        lbl = self.tc.render(self.font_small, "Имя:", (60, 64, 72))
        self.screen.blit(lbl, (content.x + 20, y))
        r = pygame.Rect(content.x + 120, y - 4, 80, 28)
        active = bool(self.settings.get("show_user"))
        pygame.draw.rect(self.screen, (56, 120, 210) if active else (220, 224, 230), r, border_radius=6)
        t = self.tc.render(self.font_small, "Да" if active else "Нет", (255, 255, 255) if active else (30, 30, 30))
        self.screen.blit(t, t.get_rect(center=r.center))
        win["user_btn"] = r
        y += 50
        r = pygame.Rect(content.x + 20, y, 240, 34)
        pygame.draw.rect(self.screen, (200, 60, 60), r, border_radius=6)
        t = self.tc.render(self.font_small, "Сбросить пользователей", (255, 255, 255))
        self.screen.blit(t, t.get_rect(center=r.center))
        win["reset_btn"] = r
        y += 44
        if st.get("msg"):
            m = self.tc.render(self.font_small, st["msg"], (60, 120, 60))
            self.screen.blit(m, (content.x + 20, y))

    def draw_about(self, win, content):
        pygame.draw.rect(self.screen, (245, 246, 248), content)
        lines = [
            "PyWin Shell",
            "Версия 1.4",
            "",
            "Оболочка на Python + Pygame.",
            "Это не настоящая операционная система.",
            "Она не заменяет Windows.",
        ]
        y = content.y + 24
        for i, line in enumerate(lines):
            f = self.font_title if i == 0 else self.font
            c = (20, 20, 20) if i < 2 else (60, 64, 72)
            t = self.tc.render(f, line, c)
            self.screen.blit(t, (content.x + 24, y))
            y += 40 if i == 0 else 26

    def music_scan(self):
        self.music_files = []
        d = os.path.join(ASSETS, "music")
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.lower().endswith((".mp3", ".ogg", ".wav")):
                    self.music_files.append(os.path.join(d, f))

    def draw_music(self, win, content):
        pygame.draw.rect(self.screen, (245, 246, 248), content)
        self.music_scan()
        y = content.y + 20
        title = self.tc.render(self.font_title, "Музыка", (20, 20, 20))
        self.screen.blit(title, (content.x + 20, y))
        y += 40
        if not self.music_files:
            t = self.tc.render(self.font_small, "Положи файлы в assets/music/", (120, 120, 120))
            self.screen.blit(t, (content.x + 20, y))
            return
        cur = self.music_files[self.music_idx] if self.music_idx < len(self.music_files) else "-"
        t = self.tc.render(self.font_small, "Сейчас: " + os.path.basename(cur), (30, 30, 30))
        self.screen.blit(t, (content.x + 20, y))
        y += 30
        for i, f in enumerate(self.music_files[:10]):
            r = pygame.Rect(content.x + 20, y, content.w - 40, 26)
            if i == self.music_idx:
                pygame.draw.rect(self.screen, (210, 225, 250), r, border_radius=4)
            t = self.tc.render(self.font_small, os.path.basename(f), (30, 30, 30))
            self.screen.blit(t, (r.x + 8, r.y + 4))
            y += 28
        btn_play = pygame.Rect(content.x + 20, content.bottom - 50, 120, 34)
        pygame.draw.rect(self.screen, (56, 120, 210), btn_play, border_radius=6)
        t = self.tc.render(self.font_small, "Играть" if not self.music_playing else "Пауза", (255, 255, 255))
        self.screen.blit(t, t.get_rect(center=btn_play.center))
        win["play_btn"] = btn_play
        btn_next = pygame.Rect(content.x + 150, content.bottom - 50, 120, 34)
        pygame.draw.rect(self.screen, (90, 96, 110), btn_next, border_radius=6)
        t = self.tc.render(self.font_small, "Следующий", (255, 255, 255))
        self.screen.blit(t, t.get_rect(center=btn_next.center))
        win["next_btn"] = btn_next

    def music_action(self, win, pos):
        if win.get("play_btn") and win["play_btn"].collidepoint(pos):
            if not self.music_files:
                return
            try:
                if self.music_playing:
                    pygame.mixer.music.pause()
                    self.music_playing = False
                else:
                    if pygame.mixer.music.get_busy():
                        pygame.mixer.music.unpause()
                    else:
                        pygame.mixer.music.load(self.music_files[self.music_idx])
                        pygame.mixer.music.play()
                    self.music_playing = True
            except Exception as e:
                self.notify("Ошибка музыки: " + str(e))
            return
        if win.get("next_btn") and win["next_btn"].collidepoint(pos):
            if self.music_files:
                self.music_idx = (self.music_idx + 1) % len(self.music_files)
                try:
                    pygame.mixer.music.load(self.music_files[self.music_idx])
                    pygame.mixer.music.play()
                    self.music_playing = True
                except Exception as e:
                    self.notify("Ошибка музыки: " + str(e))
            return

    def draw_viewer(self, win, content):
        pygame.draw.rect(self.screen, (245, 246, 248), content)
        path = win["state"].get("img_path", "")
        if not path or not os.path.exists(path):
            t = self.tc.render(self.font_small, "Открой PNG/JPG в Проводнике", (120, 120, 120))
            self.screen.blit(t, (content.x + 20, content.y + 20))
            return
        try:
            img = pygame.image.load(path).convert_alpha()
            iw, ih = img.get_size()
            scale = min(content.w / iw, content.h / ih, 1.0)
            img = pygame.transform.smoothscale(img, (int(iw * scale), int(ih * scale)))
            self.screen.blit(img, img.get_rect(center=content.center))
        except Exception as e:
            t = self.tc.render(self.font_small, "Ошибка: " + str(e), (200, 60, 60))
            self.screen.blit(t, (content.x + 20, content.y + 20))

    def weather_fetch(self, city):
        try:
            url = "https://wttr.in/" + city.replace(" ", "+") + "?format=%t|%w|%h|%C"
            req = urllib.request.Request(url, headers={"User-Agent": "curl/8"})
            with urllib.request.urlopen(req, timeout=6) as r:
                data = r.read().decode("utf-8", errors="ignore").strip()
            return data
        except Exception as e:
            return "Ошибка: " + str(e)

    def draw_weather(self, win, content):
        st = win["state"]
        pygame.draw.rect(self.screen, (245, 246, 248), content)
        y = content.y + 20
        title = self.tc.render(self.font_title, "Погода", (20, 20, 20))
        self.screen.blit(title, (content.x + 20, y))
        y += 40
        t = self.tc.render(self.font_small, "Город: " + st["city"], (30, 30, 30))
        self.screen.blit(t, (content.x + 20, y))
        y += 30
        btn = pygame.Rect(content.x + 20, y, 140, 32)
        pygame.draw.rect(self.screen, (56, 120, 210), btn, border_radius=6)
        t = self.tc.render(self.font_small, "Обновить", (255, 255, 255))
        self.screen.blit(t, t.get_rect(center=btn.center))
        win["w_btn"] = btn
        y += 44
        if st["data"]:
            for line in st["data"].split("|"):
                t = self.tc.render(self.font, line, (30, 30, 30))
                self.screen.blit(t, (content.x + 20, y))
                y += 30
        elif st["msg"]:
            t = self.tc.render(self.font_small, st["msg"], (200, 60, 60))
            self.screen.blit(t, (content.x + 20, y))

    def draw_browser(self, win, content):
        st = win["state"]
        pygame.draw.rect(self.screen, (245, 246, 248), content)
        y = content.y + 20
        title = self.tc.render(self.font_title, "Браузер", (20, 20, 20))
        self.screen.blit(title, (content.x + 20, y))
        y += 40
        field = pygame.Rect(content.x + 20, y, content.w - 140, 36)
        pygame.draw.rect(self.screen, (255, 255, 255), field, border_radius=6)
        pygame.draw.rect(self.screen, (90, 140, 220) if st["focused_field"] else (180, 184, 190), field, 1, border_radius=6)
        t = self.tc.render(self.font_small, st["url"], (30, 30, 30))
        self.screen.blit(t, (field.x + 8, field.y + 8))
        win["url_field"] = field
        btn = pygame.Rect(field.right + 10, y, 100, 36)
        pygame.draw.rect(self.screen, (56, 120, 210), btn, border_radius=6)
        t = self.tc.render(self.font_small, "Открыть", (255, 255, 255))
        self.screen.blit(t, t.get_rect(center=btn.center))
        win["open_btn"] = btn
        y += 50
        t = self.tc.render(self.font_small, "Открывает URL в системном браузере.", (120, 120, 120))
        self.screen.blit(t, (content.x + 20, y))

    def draw_calc2(self, win, content):
        st = win["state"]
        pygame.draw.rect(self.screen, (245, 246, 248), content)
        y = content.y + 20
        title = self.tc.render(self.font_title, "Инженерный", (20, 20, 20))
        self.screen.blit(title, (content.x + 20, y))
        y += 40
        field = pygame.Rect(content.x + 20, y, content.w - 40, 40)
        pygame.draw.rect(self.screen, (255, 255, 255), field, border_radius=6)
        pygame.draw.rect(self.screen, (180, 184, 190), field, 1, border_radius=6)
        t = self.tc.render(self.font_mono, st["expr"], (30, 30, 30))
        self.screen.blit(t, (field.x + 8, field.y + 8))
        y += 50
        t = self.tc.render(self.font_mono_big, st["result"], (20, 20, 20))
        self.screen.blit(t, (content.x + 20, y))
        y += 50
        t = self.tc.render(self.font_small, "Введи выражение, Enter. sin/cos/tan/log/sqrt/pi", (120, 120, 120))
        self.screen.blit(t, (content.x + 20, y))

    def draw_timer(self, win, content):
        st = win["state"]
        pygame.draw.rect(self.screen, (245, 246, 248), content)
        y = content.y + 20
        title = self.tc.render(self.font_title, "Таймер", (20, 20, 20))
        self.screen.blit(title, (content.x + 20, y))
        y += 40
        if st["running"]:
            rem = max(0.0, st["target"] - (time.time() - st["start"]))
        else:
            rem = max(0.0, st["target"] - st["elapsed"])
        txt = "%02d:%02d" % (int(rem) // 60, int(rem) % 60)
        t = self.tc.render(self.font_mono_big, txt, (20, 20, 20))
        self.screen.blit(t, (content.x + 20, y))
        y += 50
        btn = pygame.Rect(content.x + 20, y, 120, 34)
        pygame.draw.rect(self.screen, (56, 120, 210) if not st["running"] else (200, 60, 60), btn, border_radius=6)
        t = self.tc.render(self.font_small, "Старт" if not st["running"] else "Стоп", (255, 255, 255))
        self.screen.blit(t, t.get_rect(center=btn.center))
        win["t_btn"] = btn
        y += 44
        for mins in (60, 300, 600):
            r = pygame.Rect(content.x + 20, y, 100, 30)
            pygame.draw.rect(self.screen, (220, 224, 230), r, border_radius=6)
            t = self.tc.render(self.font_small, str(mins // 60) + " мин", (30, 30, 30))
            self.screen.blit(t, t.get_rect(center=r.center))
            win.setdefault("t_mins", {})[mins] = r
            y += 36

    def draw_calendar(self, win, content):
        st = win["state"]
        pygame.draw.rect(self.screen, (245, 246, 248), content)
        y = content.y + 20
        title = self.tc.render(self.font_title, "Календарь", (20, 20, 20))
        self.screen.blit(title, (content.x + 20, y))
        y += 40
        import calendar as cal
        mon, year = st["month"], st["year"]
        header = self.tc.render(self.font, cal.month_name[mon] + " " + str(year), (30, 30, 30))
        self.screen.blit(header, (content.x + 20, y))
        y += 30
        days = cal.monthcalendar(year, mon)
        x0 = content.x + 20
        cell = 40
        for wd, name in enumerate(["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]):
            t = self.tc.render(self.font_tiny, name, (120, 120, 120))
            self.screen.blit(t, (x0 + wd * cell, y))
        y += 20
        today = time.localtime()
        for row in days:
            for wd, d in enumerate(row):
                if d == 0:
                    continue
                r = pygame.Rect(x0 + wd * cell, y, cell - 4, cell - 4)
                if d == today.tm_mday and mon == today.tm_mon and year == today.tm_year:
                    pygame.draw.rect(self.screen, (56, 120, 210), r, border_radius=4)
                t = self.tc.render(self.font_small, str(d), (255, 255, 255) if d == today.tm_mday and mon == today.tm_mon and year == today.tm_year else (30, 30, 30))
                self.screen.blit(t, t.get_rect(center=r.center))
            y += cell

    def draw_trash(self, win, content):
        pygame.draw.rect(self.screen, (245, 246, 248), content)
        y = content.y + 20
        title = self.tc.render(self.font_title, "Корзина", (20, 20, 20))
        self.screen.blit(title, (content.x + 20, y))
        y += 40
        try:
            items = os.listdir(TRASH_DIR)
        except Exception:
            items = []
        if not items:
            t = self.tc.render(self.font_small, "Корзина пуста", (120, 120, 120))
            self.screen.blit(t, (content.x + 20, y))
        else:
            for it in items[:15]:
                t = self.tc.render(self.font_small, it, (30, 30, 30))
                self.screen.blit(t, (content.x + 20, y))
                y += 24
        btn = pygame.Rect(content.x + 20, content.bottom - 50, 200, 34)
        pygame.draw.rect(self.screen, (200, 60, 60), btn, border_radius=6)
        t = self.tc.render(self.font_small, "Очистить корзину", (255, 255, 255))
        self.screen.blit(t, t.get_rect(center=btn.center))
        win["clear_btn"] = btn

    def draw_taskbar(self, dt):
        bar = pygame.Rect(0, self.H - self.taskbar_h, self.W, self.taskbar_h)
        pygame.draw.rect(self.screen, (26, 28, 32), bar)
        pygame.draw.line(self.screen, (64, 68, 76), (0, self.H - self.taskbar_h), (self.W, self.H - self.taskbar_h))
        mouse = pygame.mouse.get_pos()
        hover = self.start_btn.collidepoint(mouse)
        pressed = hover and pygame.mouse.get_pressed()[0]
        self.start_btn_press += ((1.0 if pressed else 0.0) - self.start_btn_press) * min(1.0, dt * 16)
        base = (70, 76, 88) if hover else (44, 48, 56)
        col = lerp_color(base, (100, 106, 122), self.start_btn_press)
        r = self.start_btn.move(0, int(2 * self.start_btn_press))
        pygame.draw.rect(self.screen, col, r, border_radius=8)
        txt = self.tc.render(self.font_small, "Пуск", (235, 235, 235))
        self.screen.blit(txt, txt.get_rect(center=r.center))
        x = self.start_btn.right + 10
        for win in self.windows:
            r = pygame.Rect(x, self.H - 36, 160, 30)
            focused = win["state"].get("focused") and not win["minimized"]
            hover = r.collidepoint(mouse)
            col = (90, 96, 112) if hover else ((72, 78, 92) if focused else (48, 52, 60))
            pygame.draw.rect(self.screen, col, r, border_radius=6)
            t = self.tc.render(self.font_small, win["title"], (220, 220, 220))
            self.screen.blit(t, (r.x + 10, r.y + 7))
            win["task_btn"] = r
            x += 166
        if self.settings.get("show_clock"):
            clock_txt = time.strftime("%H:%M")
            clock = self.tc.render(self.font_small, clock_txt, (225, 225, 225))
            self.screen.blit(clock, (self.W - clock.get_width() - 18, self.H - 30))
        if self.current_user and self.settings.get("show_user"):
            letter = (self.current_user[0] or "?").upper()
            av = pygame.Rect(self.W - 150, self.H - 36, 28, 28)
            pygame.draw.circle(self.screen, (90, 140, 220), av.center, 14)
            lt = self.tc.render(self.font_small, letter, (255, 255, 255))
            self.screen.blit(lt, lt.get_rect(center=av.center))

    def draw_start_menu(self, dt):
        target = 1.0 if self.start_open else 0.0
        self.start_anim += (target - self.start_anim) * min(1.0, dt * 14)
        if self.start_anim < 0.01:
            self.menu_rect = None
            return
        a = ease_out_cubic(self.start_anim)
        w, h = 340, 500
        x = 10
        y = self.H - self.taskbar_h - h - int(8 * a)
        rect = pygame.Rect(x, y, w, h)
        self.menu_rect = rect
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(surf, (34, 36, 42, int(240 * a)), surf.get_rect(), border_radius=12)
        pygame.draw.rect(surf, (80, 84, 94, int(255 * a)), surf.get_rect(), 1, border_radius=12)
        search_r = pygame.Rect(10, 10, w - 20, 30)
        pygame.draw.rect(surf, (22, 24, 28), search_r, border_radius=6)
        st = self.tc.render(self.font_small, self.start_search if self.start_search else "Поиск…", (150, 154, 164) if not self.start_search else (235, 235, 235))
        surf.blit(st, (search_r.x + 8, search_r.y + 6))
        apps = self.apps
        if self.start_search:
            q = self.start_search.lower()
            apps = [a for a in self.apps if q in a["title"].lower()]
        for i, app in enumerate(apps[:12]):
            r = pygame.Rect(10, 48 + i * 40, w - 20, 34)
            pygame.draw.rect(surf, (48, 52, 60), r, border_radius=8)
            ic = pygame.Rect(r.x + 6, r.y + 4, 26, 26)
            pygame.draw.rect(surf, app["color"], ic, border_radius=4)
            g = self.tc.render(self.font_small, app["glyph"], (240, 240, 240))
            surf.blit(g, g.get_rect(center=ic.center))
            txt = self.tc.render(self.font_small, app["title"], (230, 230, 230))
            surf.blit(txt, (r.x + 40, r.y + 8))
        run_y = 48 + min(len(apps), 12) * 40 + 6
        run_r = pygame.Rect(10, run_y, w - 20, 34)
        pygame.draw.rect(surf, (60, 90, 60), run_r, border_radius=8)
        rt = self.tc.render(self.font_small, "Запустить программу…", (240, 240, 240))
        surf.blit(rt, (run_r.x + 12, run_r.y + 8))
        out = self.tc.render(self.font_small, "Выход из аккаунта", (230, 120, 120))
        surf.blit(out, (18, h - 34))
        surf.set_alpha(int(255 * a))
        self.screen.blit(surf, (rect.x, rect.y))

    def draw_context_menu(self):
        if not self.context_menu:
            return
        pos = self.context_menu["pos"]
        items = self.context_menu["items"]
        w = 220
        h = len(items) * 32 + 8
        r = pygame.Rect(pos[0], pos[1], w, h)
        if r.right > self.W:
            r.right = self.W - 4
        if r.bottom > self.H - self.taskbar_h:
            r.bottom = self.H - self.taskbar_h - 4
        self.context_menu["rect"] = r
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(surf, (38, 40, 46, 240), surf.get_rect(), border_radius=8)
        pygame.draw.rect(surf, (90, 94, 104), surf.get_rect(), 1, border_radius=8)
        for i, (label, _) in enumerate(items):
            ir = pygame.Rect(4, 4 + i * 32, w - 8, 28)
            if ir.collidepoint(pygame.mouse.get_pos()):
                pygame.draw.rect(surf, (60, 64, 74), ir, border_radius=4)
            t = self.tc.render(self.font_small, label, (235, 235, 235))
            surf.blit(t, (ir.x + 10, ir.y + 6))
        self.screen.blit(surf, (r.x, r.y))

    def draw_run_dialog(self):
        if not self.run_dialog:
            return
        dim = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 120))
        self.screen.blit(dim, (0, 0))
        w, h = 560, 160
        r = pygame.Rect((self.W - w) // 2, (self.H - h) // 2, w, h)
        pygame.draw.rect(self.screen, (40, 42, 48), r, border_radius=12)
        pygame.draw.rect(self.screen, (90, 94, 104), r, 1, border_radius=12)
        t = self.tc.render(self.font, "Запустить программу", (235, 235, 235))
        self.screen.blit(t, (r.x + 20, r.y + 16))
        field = pygame.Rect(r.x + 20, r.y + 56, w - 40, 40)
        pygame.draw.rect(self.screen, (22, 24, 28), field, border_radius=8)
        pygame.draw.rect(self.screen, (90, 140, 220), field, 1, border_radius=8)
        ft = self.tc.render(self.font, self.run_text, (235, 235, 235))
        self.screen.blit(ft, (field.x + 10, field.y + 8))
        hint = self.tc.render(self.font_small, "Enter — запустить, Esc — отмена", (150, 154, 164))
        self.screen.blit(hint, (r.x + 20, r.y + 108))

    def draw_waves(self, dt):
        for w in self.waves[:]:
            w["t"] += dt
            if w["t"] > 0.45:
                self.waves.remove(w)
                continue
            rad = int(6 + w["t"] * 140)
            a = int(170 * (1 - w["t"] / 0.45))
            if a <= 0:
                continue
            s = pygame.Surface((rad * 2 + 4, rad * 2 + 4), pygame.SRCALPHA)
            pygame.draw.circle(s, (255, 255, 255, a), (rad + 2, rad + 2), rad, 2)
            self.screen.blit(s, (w["x"] - rad - 2, w["y"] - rad - 2))

    def draw_cursor(self):
        x, y = pygame.mouse.get_pos()
        if self.cursor_img:
            self.screen.blit(self.cursor_img, (x, y))
            return
        s = self.cursor_size
        pts = [
            (x, y),
            (x, y + int(s * 0.95)),
            (x + int(s * 0.24), y + int(s * 0.72)),
            (x + int(s * 0.46), y + int(s * 1.0)),
            (x + int(s * 0.64), y + int(s * 0.94)),
            (x + int(s * 0.42), y + int(s * 0.66)),
            (x + int(s * 0.68), y + int(s * 0.66)),
        ]
        shadow = [(px + 2, py + 2) for px, py in pts]
        pygame.draw.polygon(self.screen, (0, 0, 0), shadow)
        pygame.draw.polygon(self.screen, (250, 250, 250), pts)
        pygame.draw.polygon(self.screen, (15, 15, 15), pts, 2)

    def on_click(self, pos, button=1):
        if button == 3 and self.state == "desktop" and not self.start_open and not self.run_dialog:
            self.context_menu = {
                "pos": pos,
                "items": [
                    ("Обои: файл", "wp_file"),
                    ("Обои: звёзды", "wp_stars"),
                    ("Обои: тёмные", "wp_dark"),
                    ("Обои: светлые", "wp_light"),
                    ("Параметры", "settings"),
                    ("Выход", "exit"),
                ],
            }
            return

        if self.context_menu:
            r = self.context_menu.get("rect")
            if r and r.collidepoint(pos):
                idx = (pos[1] - r.y - 4) // 32
                items = self.context_menu["items"]
                if 0 <= idx < len(items):
                    self.context_action(items[idx][1])
                self.context_menu = None
                return
            else:
                self.context_menu = None

        if self.state == "auth":
            card_w = min(420, self.W - 80)
            card_h = 360
            card = pygame.Rect((self.W - card_w) // 2, (self.H - card_h) // 2, card_w, card_h)
            login_rect = pygame.Rect(card.x + 28, card.y + 100, card.w - 56, 42)
            pw_rect = pygame.Rect(card.x + 28, card.y + 162, card.w - 56, 42)
            btn = pygame.Rect(card.x + 28, card.y + 230, card.w - 56, 44)
            if login_rect.collidepoint(pos):
                self.active_field = "login"
            elif pw_rect.collidepoint(pos):
                self.active_field = "password"
            elif btn.collidepoint(pos):
                self.auth_submit()
            return

        if self.run_dialog:
            r = pygame.Rect((self.W - 560) // 2, (self.H - 160) // 2, 560, 160)
            field = pygame.Rect(r.x + 20, r.y + 56, 520, 40)
            if field.collidepoint(pos):
                pass
            elif not r.collidepoint(pos):
                self.run_dialog = False
            return

        if self.state != "desktop":
            return

        if self.start_btn.collidepoint(pos):
            self.start_open = not self.start_open
            self.start_search = ""
            return

        if self.start_open and self.menu_rect:
            search_r = pygame.Rect(self.menu_rect.x + 10, self.menu_rect.y + 10, self.menu_rect.w - 20, 30)
            if search_r.collidepoint(pos):
                self.start_search_active = True
                return
            self.start_search_active = False
            if self.menu_rect.collidepoint(pos):
                if pos[1] > self.menu_rect.bottom - 40:
                    self.current_user = None
                    self.state = "auth"
                    self.start_open = False
                    self.login_text = ""
                    self.pw_text = ""
                    self.auth_msg = ""
                    self.windows = []
                    return
                q = self.start_search.lower()
                apps = [a for a in self.apps if (not q) or (q in a["title"].lower())][:12]
                run_y = self.menu_rect.y + 48 + len(apps) * 40 + 6
                if run_y <= pos[1] <= run_y + 34:
                    self.run_dialog = True
                    self.run_text = ""
                    self.start_open = False
                    return
                if pos[1] >= self.menu_rect.y + 48:
                    idx = (pos[1] - (self.menu_rect.y + 48)) // 40
                    if 0 <= idx < len(apps):
                        self.open_app(apps[idx])
                        self.start_open = False
                        return
            else:
                self.start_open = False

        x = self.start_btn.right + 10
        for win in self.windows:
            r = pygame.Rect(x, self.H - 36, 160, 30)
            if r.collidepoint(pos):
                self.focus_window(win)
                return
            x += 166

        for win in reversed(self.windows[:]):
            if win["minimized"]:
                continue
            if win["close"].collidepoint(pos):
                win["closing"] = True
                return
            if win["min"].collidepoint(pos):
                win["minimized"] = True
                return
            if win["rect"].collidepoint(pos):
                self.windows.remove(win)
                self.windows.append(win)
                self.focus_window(win)
                title_rect = pygame.Rect(win["rect"].x, win["rect"].y, win["rect"].w, 38)
                if title_rect.collidepoint(pos):
                    self.dragging = win
                    self.drag_offset = (pos[0] - win["rect"].x, pos[1] - win["rect"].y)
                    return
                content = pygame.Rect(win["rect"].x + 2, win["rect"].y + 40,
                                      win["rect"].w - 4, win["rect"].h - 42)
                if content.collidepoint(pos):
                    app = win["app"]
                    if app == "calculator":
                        self.calc_click(win, pos, content)
                    elif app == "files":
                        if "search" in win["state"]:
                            sr = pygame.Rect(content.right - 210, content.y + 3, 200, 22)
                            if sr.collidepoint(pos):
                                win["state"]["search_active"] = True
                            else:
                                win["state"]["search_active"] = False
                        self.files_click(win, pos, content, button)
                    elif app == "paint":
                        self.paint_click(win, pos, content)
                    elif app == "settings":
                        self.settings_click(win, pos)
                    elif app == "clock":
                        if win.get("sw_btn") and win["sw_btn"].collidepoint(pos):
                            st = win["state"]
                            if st["sw_running"]:
                                st["sw_elapsed"] = time.time() - st["sw_start"]
                                st["sw_running"] = False
                            else:
                                st["sw_start"] = time.time() - st["sw_elapsed"]
                                st["sw_running"] = True
                    elif app == "music":
                        self.music_action(win, pos)
                    elif app == "weather":
                        if win.get("w_btn") and win["w_btn"].collidepoint(pos):
                            win["state"]["data"] = self.weather_fetch(win["state"]["city"])
                    elif app == "browser":
                        if win.get("url_field") and win["url_field"].collidepoint(pos):
                            win["state"]["focused_field"] = True
                        elif win.get("open_btn") and win["open_btn"].collidepoint(pos):
                            try:
                                webbrowser.open(win["state"]["url"])
                                self.notify("Открыто в браузере")
                            except Exception as e:
                                self.notify("Ошибка: " + str(e))
                        else:
                            win["state"]["focused_field"] = False
                    elif app == "timer":
                        st = win["state"]
                        if win.get("t_btn") and win["t_btn"].collidepoint(pos):
                            if st["running"]:
                                st["elapsed"] = time.time() - st["start"]
                                st["running"] = False
                            else:
                                st["start"] = time.time()
                                st["running"] = True
                        for mins, r in win.get("t_mins", {}).items():
                            if r.collidepoint(pos):
                                st["target"] = mins
                                st["elapsed"] = 0
                                st["running"] = False
                    elif app == "trash":
                        if win.get("clear_btn") and win["clear_btn"].collidepoint(pos):
                            try:
                                for f in os.listdir(TRASH_DIR):
                                    full = os.path.join(TRASH_DIR, f)
                                    if os.path.isfile(full):
                                        os.remove(full)
                                    elif os.path.isdir(full):
                                        shutil.rmtree(full)
                                self.notify("Корзина очищена")
                            except Exception as e:
                                self.notify("Ошибка: " + str(e))
                    elif app == "notepad":
                        win["state"]["focused"] = True
                    elif app == "cmd":
                        win["state"]["focused"] = True
                return

        for item in self.desktop_icons:
            if item["rect"].collidepoint(pos):
                self.icon_press[item["app"]["id"]] = 1.0
                self.play(self.click_snd)
                self.open_app(item["app"])
                return

    def context_action(self, act):
        if act.startswith("wp_"):
            key = act[3:]
            self.settings.set("wallpaper", key)
            self.rebuild_wallpaper()
            self.notify("Обои изменены")
        elif act == "settings":
            for a in self.apps:
                if a["id"] == "settings":
                    self.open_app(a)
        elif act == "exit":
            self.state = "shutdown"
            self.shutdown_t = 0.0

    def settings_click(self, win, pos):
        st = win["state"]
        for key, r in win.get("wp_btns", {}).items():
            if r.collidepoint(pos):
                self.settings.set("wallpaper", key)
                self.rebuild_wallpaper()
                st["msg"] = "Обои изменены"
                return
        for size, r in win.get("cs_btns", {}).items():
            if r.collidepoint(pos):
                self.settings.set("cursor_size", size)
                self.cursor_size = size
                if self.cursor_img:
                    self.cursor_img = pygame.transform.smoothscale(
                        self.load_image("cursor.png", alpha=True), (size, size)
                    )
                st["msg"] = "Размер курсора: " + str(size)
                return
        if win.get("sound_btn") and win["sound_btn"].collidepoint(pos):
            v = not bool(self.settings.get("sound"))
            self.settings.set("sound", v)
            st["msg"] = "Звук: " + ("вкл" if v else "выкл")
            return
        if win.get("clock_btn") and win["clock_btn"].collidepoint(pos):
            v = not bool(self.settings.get("show_clock"))
            self.settings.set("show_clock", v)
            st["msg"] = "Часы: " + ("вкл" if v else "выкл")
            return
        if win.get("user_btn") and win["user_btn"].collidepoint(pos):
            v = not bool(self.settings.get("show_user"))
            self.settings.set("show_user", v)
            st["msg"] = "Имя: " + ("вкл" if v else "выкл")
            return
        if win.get("reset_btn") and win["reset_btn"].collidepoint(pos):
            self.users.clear()
            st["msg"] = "Все пользователи удалены"

    def calc_click(self, win, pos, content):
        disp_rect, buttons = self.calc_buttons_rects(content)
        for label, r in buttons:
            if r.collidepoint(pos):
                self.calc_press(win, label)
                return

    def on_key(self, event):
        if self.run_dialog:
            if event.key == pygame.K_ESCAPE:
                self.run_dialog = False
                return
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                ok, msg = self.launch_program(self.run_text)
                self.run_dialog = False
                if not ok:
                    self.notify(msg)
                return
            if event.key == pygame.K_BACKSPACE:
                self.run_text = self.run_text[:-1]
                return
            if event.unicode and event.unicode.isprintable():
                self.run_text += event.unicode
            return

        if self.state == "auth":
            if event.key == pygame.K_TAB:
                self.auth_mode = "register" if self.auth_mode == "login" else "login"
                self.auth_msg = ""
                self.pw_text = ""
                return
            if event.key == pygame.K_BACKSPACE:
                if self.active_field == "login":
                    self.login_text = self.login_text[:-1]
                else:
                    self.pw_text = self.pw_text[:-1]
                return
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.auth_submit()
                return
            if event.unicode and event.unicode.isprintable():
                if self.active_field == "login":
                    if len(self.login_text) < 32:
                        self.login_text += event.unicode
                else:
                    if len(self.pw_text) < 32:
                        self.pw_text += event.unicode
            return

        if self.state != "desktop":
            return

        if self.start_open and getattr(self, "start_search_active", False):
            if event.key == pygame.K_BACKSPACE:
                self.start_search = self.start_search[:-1]
                return
            if event.key == pygame.K_ESCAPE:
                self.start_open = False
                self.start_search_active = False
                return
            if event.unicode and event.unicode.isprintable():
                self.start_search += event.unicode
                return

        if event.key == pygame.K_F1:
            self.start_open = not self.start_open
            self.start_search = ""
            return

        if event.key == pygame.K_TAB and (event.mod & pygame.KMOD_ALT):
            if len(self.windows) > 1:
                self.windows.append(self.windows.pop(0))
                self.focus_window(self.windows[-1])
            return

        if event.key == pygame.K_F4 and (event.mod & pygame.KMOD_ALT):
            for win in reversed(self.windows):
                if win["state"].get("focused"):
                    win["closing"] = True
                    return

        if event.key == pygame.K_t and (event.mod & pygame.KMOD_CTRL) and (event.mod & pygame.KMOD_ALT):
            for a in self.apps:
                if a["id"] == "cmd":
                    self.open_app(a)
                    return
        if event.key == pygame.K_e and (event.mod & pygame.KMOD_CTRL) and (event.mod & pygame.KMOD_ALT):
            for a in self.apps:
                if a["id"] == "files":
                    self.open_app(a)
                    return

        for win in reversed(self.windows):
            if win["state"].get("focused") and not win["minimized"]:
                if win["app"] == "notepad":
                    self.notepad_key(win, event)
                elif win["app"] == "cmd":
                    self.cmd_key(win, event)
                elif win["app"] == "browser" and win["state"].get("focused_field"):
                    st = win["state"]
                    if event.key == pygame.K_BACKSPACE:
                        st["url"] = st["url"][:-1]
                    elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        try:
                            webbrowser.open(st["url"])
                            self.notify("Открыто в браузере")
                        except Exception as e:
                            self.notify("Ошибка: " + str(e))
                    elif event.unicode and event.unicode.isprintable():
                        st["url"] += event.unicode
                elif win["app"] == "calc2":
                    st = win["state"]
                    if event.key == pygame.K_BACKSPACE:
                        st["expr"] = st["expr"][:-1]
                    elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        try:
                            ns = {"sin": math.sin, "cos": math.cos, "tan": math.tan,
                                  "log": math.log, "sqrt": math.sqrt, "pi": math.pi}
                            st["result"] = str(eval(st["expr"], {"__builtins__": {}}, ns))
                        except Exception:
                            st["result"] = "Ошибка"
                    elif event.unicode and event.unicode.isprintable():
                        st["expr"] += event.unicode
                return

    def run(self):
        while self.running:
            dt = self.clock.tick(FPS) / 1000.0
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.state = "shutdown"
                    self.shutdown_t = 0.0
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        if self.context_menu:
                            self.context_menu = None
                        elif self.run_dialog:
                            self.run_dialog = False
                        elif self.state == "desktop":
                            self.state = "shutdown"
                            self.shutdown_t = 0.0
                        else:
                            self.running = False
                    else:
                        self.on_key(event)
                elif event.type == pygame.MOUSEBUTTONDOWN:
                    if event.button == 1:
                        self.on_click(event.pos, 1)
                        self.waves.append({"x": event.pos[0], "y": event.pos[1], "t": 0.0})
                    elif event.button == 3:
                        self.on_click(event.pos, 3)
                elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                    self.dragging = None
                    for win in self.windows:
                        if win["app"] == "paint":
                            win["state"]["drawing"] = False
                            win["state"]["last"] = None
                elif event.type == pygame.MOUSEMOTION:
                    if self.dragging:
                        win = self.dragging
                        x = event.pos[0] - self.drag_offset[0]
                        y = event.pos[1] - self.drag_offset[1]
                        win["rect"].x = clamp(x, 0, self.W - win["rect"].w)
                        win["rect"].y = clamp(y, 0, self.H - self.taskbar_h - win["rect"].h)
                    for win in self.windows:
                        if win["app"] == "paint" and win["state"]["drawing"]:
                            self.paint_draw(win, event.pos)
            for win in self.windows[:]:
                if win["closing"]:
                    win["anim"] -= dt * 4
                    if win["anim"] <= 0:
                        self.windows.remove(win)
                else:
                    win["anim"] = clamp(win["anim"] + dt * 4, 0.0, 1.0)
            if self.state == "boot":
                self.draw_boot(dt)
            elif self.state == "shutdown":
                self.draw_shutdown(dt)
            elif self.state == "auth":
                self.draw_auth(dt)
            else:
                self.update_wallpaper(dt)
                self.draw_desktop_icons(dt)
                for win in self.windows:
                    self.draw_window(win, dt)
                self.draw_taskbar(dt)
                self.draw_start_menu(dt)
                self.draw_run_dialog()
                self.draw_context_menu()
                self.draw_notifications(dt)
                self.draw_waves(dt)
            self.draw_cursor()
            pygame.display.flip()
        pygame.quit()


if __name__ == "__main__":
    Shell().run()