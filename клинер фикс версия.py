import os
import sys
import shutil
import threading
import ctypes
from pathlib import Path
import customtkinter as ctk

# Настройка темы
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def run_as_admin():
    """Перезапускает скрипт с запросом прав администратора (UAC)."""
    if is_admin():
        return
    try:
        script = os.path.abspath(sys.argv[0])
        params = " ".join([f'"{arg}"' for arg in sys.argv[1:]])
        if script.lower().endswith(".py"):
            # Запуск через pythonw.exe или python.exe без лишних окон
            exe = sys.executable
            if exe.lower().endswith("python.exe"):
                pythonw = Path(exe).with_name("pythonw.exe")
                if pythonw.exists():
                    exe = str(pythonw)
            cmd_params = f'"{script}" {params}'.strip()
        else:
            exe = script
            cmd_params = params

        ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, cmd_params, None, 1)
        if int(ret) > 32:
            sys.exit(0)
    except Exception:
        pass


def format_bytes(size: int) -> str:
    for unit in ["Б", "КБ", "МБ", "ГБ", "ТБ"]:
        if size < 1024:
            return f"{size:.2f} {unit}"
        size /= 1024
    return f"{size:.2f} ПБ"


def get_folder_size(paths: list[Path]) -> int:
    total = 0
    for base in paths:
        try:
            if not base.exists():
                continue
            for root, _, files in os.walk(base, onerror=lambda e: None):
                for name in files:
                    try:
                        total += (Path(root) / name).stat().st_size
                    except OSError:
                        pass
        except OSError:
            pass
    return total


def clean_folder_contents(paths: list[Path], log_callback) -> tuple[int, int]:
    freed = 0
    deleted_count = 0
    skipped_count = 0

    for base in paths:
        try:
            if not base.exists():
                continue
            items = list(base.iterdir())
        except OSError:
            log_callback("  ↳ Нет доступа к папке (пропущено)")
            continue

        for item in items:
            try:
                if item.is_file() or item.is_symlink():
                    size = item.stat().st_size
                    item.unlink()
                    freed += size
                    deleted_count += 1
                elif item.is_dir():
                    size = get_folder_size([item])
                    shutil.rmtree(item, ignore_errors=False)
                    freed += size
                    deleted_count += 1
            except OSError:
                # Файл занят процессом или закрыт правами — безопасно пропускаем
                skipped_count += 1

    msg = f"  ↳ Удалено объектов: {deleted_count} ({format_bytes(freed)})"
    if skipped_count:
        msg += f" | Пропущено занятых: {skipped_count}"
    log_callback(msg)
    return freed, deleted_count


def empty_recycle_bin() -> bool:
    # SHERB_NOCONFIRMATION (1) | SHERB_NOPROGRESSUI (2) | SHERB_NOSOUND (4)
    try:
        res = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 7)
        return res == 0
    except Exception:
        return False


class PCCleanerApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("PC Cleaner • Быстрая очистка Windows")
        self.geometry("760x640")
        self.minsize(680, 520)
        self.resizable(True, True)

        # Определение путей очистки
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        win_dir = Path(os.environ.get("WINDIR", "C:\\Windows"))

        self.targets = {
            "user_temp": {
                "title": "Временные файлы пользователя (%TEMP%)",
                "desc": "Кэш установщиков и временные данные программ",
                "paths": [Path(os.environ.get("TEMP", ""))],
                "default": True,
            },
            "win_temp": {
                "title": "Системные временные файлы (Windows\\Temp)",
                "desc": "Системный мусор (требуются права администратора)",
                "paths": [win_dir / "Temp"],
                "default": True,
            },
            "thumbnails": {
                "title": "Кэш миниатюр и иконок проводника",
                "desc": "Эскизы картинок и видео (создадутся заново при открытии папок)",
                "paths": [local_app / "Microsoft" / "Windows" / "Explorer"],
                "default": True,
            },
            "win_update": {
                "title": "Кэш загрузок Центра обновления Windows",
                "desc": "Старые пакеты обновлений (SoftwareDistribution\\Download)",
                "paths": [win_dir / "SoftwareDistribution" / "Download"],
                "default": False,
            },
            "crash_dumps": {
                "title": "Дампы сбоев и отчёты об ошибках (CrashDumps)",
                "desc": "Файлы аварийного завершения приложений",
                "paths": [local_app / "CrashDumps"],
                "default": True,
            },
        }

        self.checkboxes: dict[str, ctk.CTkCheckBox] = {}
        self.size_labels: dict[str, ctk.CTkLabel] = {}
        self.recycle_var = ctk.BooleanVar(value=True)

        self._build_ui()

    def _build_ui(self):
        # Верхняя панель
        header = ctk.CTkFrame(self, corner_radius=12)
        header.pack(side="top", fill="x", padx=20, pady=(16, 8))

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="left", padx=16, pady=12)

        ctk.CTkLabel(
            title_box,
            text="PC Cleaner",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).pack(anchor="w")

        admin_text = (
            "Режим: Администратор (полный доступ)"
            if is_admin()
            else "Режим: Обычный пользователь (часть системных папок недоступна)"
        )
        admin_color = "#4ade80" if is_admin() else "#fbbf24"
        ctk.CTkLabel(
            title_box,
            text=admin_text,
            font=ctk.CTkFont(size=12),
            text_color=admin_color,
        ).pack(anchor="w")

        self.total_label = ctk.CTkLabel(
            header,
            text="Найдено: —",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#60a5fa",
        )
        self.total_label.pack(side="right", padx=18)

        # Кнопки действий закрепляем снизу
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(side="bottom", fill="x", padx=20, pady=(8, 16))

        self.scan_btn = ctk.CTkButton(
            btn_frame,
            text="Анализ",
            height=42,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#334155",
            hover_color="#475569",
            command=self.start_scan,
        )
        self.scan_btn.pack(side="left", expand=True, fill="x", padx=(0, 8))

        self.clean_btn = ctk.CTkButton(
            btn_frame,
            text="Очистить выбранное",
            height=42,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            command=self.start_clean,
        )
        self.clean_btn.pack(side="right", expand=True, fill="x", padx=(8, 0))

        # Лог и прогресс-бар над кнопками
        self.log_box = ctk.CTkTextbox(self, height=110, corner_radius=10, font=ctk.CTkFont(size=12))
        self.log_box.pack(side="bottom", fill="x", padx=20, pady=(4, 6))
        self.log("Готово к работе. Нажми «Анализ», чтобы оценить объём мусора.")

        self.progress = ctk.CTkProgressBar(self, height=8)
        self.progress.pack(side="bottom", fill="x", padx=20, pady=(8, 4))
        self.progress.set(0)

        # Список категорий
        list_frame = ctk.CTkScrollableFrame(self, corner_radius=12)
        list_frame.pack(side="top", fill="both", expand=True, padx=20, pady=6)

        for key, info in self.targets.items():
            row = ctk.CTkFrame(list_frame, fg_color=("gray88", "gray17"), corner_radius=8)
            row.pack(fill="x", pady=4, padx=4)

            var = ctk.BooleanVar(value=info["default"])
            cb = ctk.CTkCheckBox(
                row,
                text=info["title"],
                variable=var,
                font=ctk.CTkFont(size=13, weight="bold"),
            )
            cb.pack(side="left", padx=12, pady=8, anchor="w")
            self.checkboxes[key] = cb

            sz_lbl = ctk.CTkLabel(
                row,
                text="—",
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color="#94a3b8",
            )
            sz_lbl.pack(side="right", padx=14)
            self.size_labels[key] = sz_lbl

        # Корзина отдельным пунктом
        bin_row = ctk.CTkFrame(list_frame, fg_color=("gray88", "gray17"), corner_radius=8)
        bin_row.pack(fill="x", pady=4, padx=4)
        ctk.CTkCheckBox(
            bin_row,
            text="Очистить Корзину Windows",
            variable=self.recycle_var,
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(side="left", padx=12, pady=8)

    def log(self, message: str):
        self.after(0, self._append_log, message)

    def _append_log(self, message: str):
        self.log_box.insert("end", message + "\n")
        self.log_box.see("end")

    def _set_buttons_state(self, state: str):
        self.after(0, lambda: self.scan_btn.configure(state=state))
        self.after(0, lambda: self.clean_btn.configure(state=state))

    def start_scan(self):
        self._set_buttons_state("disabled")
        self.progress.set(0)
        self.log("\n[Анализ] Подсчёт размера временных файлов...")
        threading.Thread(target=self._scan_worker, daemon=True).start()

    def _scan_worker(self):
        try:
            total_bytes = 0
            keys = list(self.targets.keys())
            for idx, key in enumerate(keys, 1):
                info = self.targets[key]
                size = get_folder_size(info["paths"])
                total_bytes += size
                self.after(0, lambda k=key, s=size: self.size_labels[k].configure(text=format_bytes(s)))
                self.after(0, lambda p=idx / len(keys): self.progress.set(p))

            self.after(0, lambda: self.total_label.configure(text=f"Найдено: {format_bytes(total_bytes)}"))
            self.log(f"[Анализ завершён] Можно освободить примерно {format_bytes(total_bytes)}.")
        except Exception as exc:
            self.log(f"[Ошибка анализа] {exc}")
        finally:
            self._set_buttons_state("normal")

    def start_clean(self):
        self._set_buttons_state("disabled")
        self.progress.set(0)
        self.log("\n[Очистка] Запуск удаления выбранных категорий...")
        threading.Thread(target=self._clean_worker, daemon=True).start()

    def _clean_worker(self):
        try:
            total_freed = 0
            selected_keys = [k for k, cb in self.checkboxes.items() if cb.get() == 1]
            steps = len(selected_keys) + (1 if self.recycle_var.get() else 0)
            current_step = 0

            for key in selected_keys:
                info = self.targets[key]
                self.log(f"• Очистка: {info['title']}")
                freed, _ = clean_folder_contents(info["paths"], self.log)
                total_freed += freed
                self.after(0, lambda k=key: self.size_labels[k].configure(text="0.00 Б"))
                current_step += 1
                if steps:
                    self.after(0, lambda p=current_step / steps: self.progress.set(p))

            if self.recycle_var.get():
                self.log("• Очистка Корзины Windows...")
                empty_recycle_bin()
                current_step += 1
                if steps:
                    self.after(0, lambda p=current_step / steps: self.progress.set(p))

            self.after(0, lambda: self.total_label.configure(text=f"Очищено: {format_bytes(total_freed)}"))
            self.log(f"[Готово] Освобождено места: {format_bytes(total_freed)}.")
        except Exception as exc:
            self.log(f"[Ошибка очистки] {exc}")
        finally:
            self._set_buttons_state("normal")


if __name__ == "__main__":
    run_as_admin()
    app = PCCleanerApp()
    app.mainloop()
