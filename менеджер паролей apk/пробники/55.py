# password_manager_gui_fixed.py
import os
import sqlite3
import secrets
import string
import json
import shutil
import pyperclip
import base64
import webbrowser
from datetime import datetime
from typing import Optional, List, Dict, Any

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

import tkinter as tk
from tkinter import simpledialog, messagebox, ttk, filedialog

# ---------------- Config ----------------
DB_FILE = "passwords.db"
META_FILE = "pm_meta.json"
SALT_BYTES = 16
KDF_ITERS = 200_000
APP_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------------- Utilities / Crypto ----------------
def derive_key_from_password(password: str, salt: bytes) -> bytes:
    pw = password.encode("utf-8")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=KDF_ITERS,
    )
    return base64.urlsafe_b64encode(kdf.derive(pw))


def load_meta() -> Dict[str, Any]:
    """Надёжно загружает meta, возвращает dict (в т.ч. при повреждённом/старом файле)."""
    if not os.path.exists(META_FILE):
        return {}
    try:
        with open(META_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
        # если по какой-то причине там список или строка — заменяем на пустой dict
        return {}
    except Exception:
        return {}


def save_meta(d: Dict[str, Any]) -> None:
    try:
        with open(META_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        try:
            os.chmod(META_FILE, 0o600)
        except Exception:
            pass
    except Exception as e:
        # не критично — показываем предупреждение, но не ломаем выполнение
        print("Не удалось сохранить meta:", e)


def setup_master_password_flow() -> Fernet:
    meta = load_meta()
    root = tk.Tk()
    root.withdraw()
    # Если соль не задана — первый запуск, создаём мастер-пароль
    if not isinstance(meta, dict) or not meta.get("salt"):
        messagebox.showinfo("Первый запуск", "Необходимо задать мастер-пароль.")
        while True:
            pw = simpledialog.askstring("Мастер-пароль", "Введите мастер-пароль:", show="*")
            if pw is None:
                raise SystemExit("Мастер-пароль не задан. Выход.")
            pw2 = simpledialog.askstring("Подтвердите", "Подтвердите мастер-пароль:", show="*")
            if pw != pw2:
                messagebox.showerror("Ошибка", "Пароли не совпадают — попробуйте ещё.")
                continue
            salt = secrets.token_bytes(SALT_BYTES)
            key = derive_key_from_password(pw, salt)
            meta = {"salt": base64.b64encode(salt).decode("ascii")}
            save_meta(meta)
            return Fernet(key)
    else:
        # Есть соль — запрашиваем пароль
        salt = base64.b64decode(meta["salt"].encode("ascii"))
        for _ in range(3):
            pw = simpledialog.askstring("Мастер-пароль", "Введите мастер-пароль:", show="*")
            if pw is None:
                raise SystemExit("Мастер-пароль не введён. Выход.")
            key = derive_key_from_password(pw, salt)
            try:
                # Попытка создать Fernet — если ключ неверный, при создании проблем не будет,
                # но при дешифровании может возникнуть ошибка — мы считаем, что создание достаточно.
                return Fernet(key)
            except Exception:
                messagebox.showerror("Ошибка", "Неверный мастер-пароль.")
        raise SystemExit("Слишком много неверных попыток. Выход.")

# ---------------- Database ----------------
def init_db():
    """Создаёт таблицу, а также аккуратно добавляет недостающие колонки (если база — старая)."""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    # Создаём таблицу с ожидаемой схемой
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS passwords (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            service TEXT NOT NULL,
            encrypted_password TEXT NOT NULL,
            category TEXT,
            created_at TEXT
        )
    """)
    conn.commit()

    # Убедимся, что все колонки присутствуют (на случай старой БД)
    cursor.execute("PRAGMA table_info(passwords)")
    cols = [c[1] for c in cursor.fetchall()]
    needed = {
        "service": "TEXT NOT NULL DEFAULT ''",
        "encrypted_password": "TEXT NOT NULL DEFAULT ''",
        "category": "TEXT",
        "created_at": "TEXT"
    }
    for name, definition in needed.items():
        if name not in cols:
            try:
                cursor.execute(f"ALTER TABLE passwords ADD COLUMN {name} {definition}")
            except Exception:
                # игнорируем — несовместимые старые схемы могут требовать миграции вручную
                pass
    conn.commit()
    conn.close()
    try:
        os.chmod(DB_FILE, 0o600)
    except Exception:
        pass

# ---------------- Core operations ----------------
def generate_password(length=16, use_lower=True, use_upper=True, use_digits=True, use_specials=True) -> str:
    chars = ""
    if use_lower: chars += string.ascii_lowercase
    if use_upper: chars += string.ascii_uppercase
    if use_digits: chars += string.digits
    if use_specials: chars += string.punctuation
    if not chars:
        raise ValueError("Нужно выбрать хотя бы один тип символов")
    return ''.join(secrets.choice(chars) for _ in range(length))

def save_password(service: str, plain_password: str, cipher: Fernet, category: Optional[str]=None) -> int:
    encrypted = cipher.encrypt(plain_password.encode()).decode()
    created_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO passwords (service, encrypted_password, category, created_at) VALUES (?, ?, ?, ?)",
        (service, encrypted, category, created_at)
    )
    conn.commit()
    last_id = cursor.lastrowid
    conn.close()
    return last_id

def get_all_passwords(cipher: Fernet, order_desc=True) -> List[Dict[str, Any]]:
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    order = "DESC" if order_desc else "ASC"
    cur.execute(f"SELECT id, service, encrypted_password, category, created_at FROM passwords ORDER BY created_at {order}")
    rows = cur.fetchall()
    conn.close()
    out = []
    for r in rows:
        try:
            pwd = cipher.decrypt(r[2].encode()).decode()
        except Exception:
            pwd = "<расшифровать не удалось>"
        out.append({"id": r[0], "service": r[1], "password": pwd, "category": r[3], "created_at": r[4]})
    return out

def get_by_query(term: str, cipher: Fernet) -> List[Dict[str, Any]]:
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    like_term = f"%{term}%"
    try:
        _id = int(term)
    except Exception:
        _id = None
    if _id is not None:
        cur.execute("""SELECT id, service, encrypted_password, category, created_at 
                       FROM passwords WHERE id = ? OR service LIKE ? OR category LIKE ? OR created_at LIKE ?""",
                    (_id, like_term, like_term, like_term))
    else:
        cur.execute("""SELECT id, service, encrypted_password, category, created_at 
                       FROM passwords WHERE service LIKE ? OR category LIKE ? OR created_at LIKE ?""",
                    (like_term, like_term, like_term))
    rows = cur.fetchall()
    conn.close()
    res = []
    for r in rows:
        try:
            pwd = cipher.decrypt(r[2].encode()).decode()
        except Exception:
            pwd = "<ошибка дешифрования>"
        res.append({"id": r[0], "service": r[1], "password": pwd, "category": r[3], "created_at": r[4]})
    return res

def get_by_id(id_: int, cipher: Fernet):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT service, encrypted_password FROM passwords WHERE id=?", (id_,))
    row = cur.fetchone()
    conn.close()
    if row:
        try:
            return row[0], cipher.decrypt(row[1].encode()).decode()
        except Exception:
            return row[0], "<ошибка дешифрования>"
    return None, None

def update_password_by_id(id_: int, new_password: str, cipher: Fernet):
    encrypted = cipher.encrypt(new_password.encode()).decode()
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("UPDATE passwords SET encrypted_password=? WHERE id=?", (encrypted, id_))
    conn.commit()
    conn.close()

def delete_password_by_id(id_: int):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("DELETE FROM passwords WHERE id=?", (id_,))
    conn.commit()
    conn.close()

def delete_all_passwords(confirm_dialog=True):
    if confirm_dialog and not messagebox.askyesno("Очистка", "Вы уверены, что хотите удалить все записи?"):
        return False
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("DELETE FROM passwords")
    conn.commit()
    conn.close()
    if confirm_dialog:
        messagebox.showinfo("Очистка", "Все записи удалены.")
    return True

def try_copy_to_clipboard(text: str):
    try:
        pyperclip.copy(text)
        return True
    except Exception:
        return False

def export_passwords_to_file(cipher: Fernet, filepath: str):
    data = get_all_passwords(cipher, order_desc=False)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    messagebox.showinfo("Экспорт", f"Экспорт завершён: {os.path.abspath(filepath)}")

def import_passwords_from_file(cipher: Fernet, filepath: str):
    with open(filepath, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
        except Exception:
            messagebox.showerror("Ошибка", "Неверный формат JSON-файла.")
            return

    # Поддерживаем несколько форматов: список словарей, или словарь с ключом 'passwords'
    if isinstance(data, dict) and "passwords" in data and isinstance(data["passwords"], list):
        items = data["passwords"]
    elif isinstance(data, list):
        items = data
    else:
        messagebox.showerror("Ошибка", "Ожидается список записей или {'passwords': [...]}.")
        return

    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    imported = 0
    for item in items:
        # некоторые файлы могут содержать строки — пропускаем их
        if isinstance(item, dict):
            pwd = item.get("password") or item.get("pwd") or item.get("pass")  # гибкость
            svc = item.get("service") or item.get("service_name") or item.get("site") or item.get("name")
            cat = item.get("category")
            created = item.get("created_at") or item.get("date")
            if pwd is None or svc is None:
                # если в json хранится уже расшифрованный список простых строк — пропускаем
                continue
            enc = cipher.encrypt(pwd.encode()).decode()
            cur.execute("INSERT INTO passwords (service, encrypted_password, category, created_at) VALUES (?, ?, ?, ?)",
                        (svc, enc, cat, created))
            imported += 1
    conn.commit()
    conn.close()
    messagebox.showinfo("Импорт", f"Импорт завершён: {imported} записей.")

def backup_db_file() -> str:
    app_dir = APP_DIR
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = os.path.join(app_dir, f"passwords_backup_{stamp}.db")
    try:
        shutil.copy(DB_FILE, target)
        messagebox.showinfo("Бэкап", f"Создан файл: {target}")
    except Exception as e:
        messagebox.showerror("Бэкап", f"Не удалось создать бэкап: {e}")
    return target

def reencrypt_all_passwords(old_cipher: Fernet) -> Optional[Fernet]:
    """Смена мастер-пароля с пере-шифрованием всех записей."""
    new_pw = simpledialog.askstring("Новый мастер-пароль", "Введите новый мастер-пароль:", show="*")
    if not new_pw:
        return None
    new_pw2 = simpledialog.askstring("Подтверждение", "Повторите новый мастер-пароль:", show="*")
    if new_pw != new_pw2:
        messagebox.showerror("Ошибка", "Пароли не совпадают.")
        return None

    # Считываем все записи и расшифровываем
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT id, encrypted_password FROM passwords")
    rows = cur.fetchall()

    plain_by_id = {}
    try:
        for id_, enc in rows:
            plain_by_id[id_] = old_cipher.decrypt(enc.encode()).decode()
    except Exception:
        messagebox.showerror("Ошибка", "Не удалось расшифровать некоторые записи. Операция отменена.")
        conn.close()
        return None

    salt = secrets.token_bytes(SALT_BYTES)
    new_key = derive_key_from_password(new_pw, salt)
    new_cipher = Fernet(new_key)

    for id_, plain in plain_by_id.items():
        new_enc = new_cipher.encrypt(plain.encode()).decode()
        cur.execute("UPDATE passwords SET encrypted_password=? WHERE id=?", (new_enc, id_))
    conn.commit()
    conn.close()

    meta = load_meta()
    meta["salt"] = base64.b64encode(salt).decode("ascii")
    save_meta(meta)

    messagebox.showinfo("Готово", "Мастер-пароль обновлён и все записи перешифрованы.")
    return new_cipher

# ---------------- GUI ----------------
class PasswordManagerApp(tk.Tk):
    def __init__(self, cipher):
        super().__init__()
        self.cipher = cipher

        # Инициализация темы
        self.theme = load_meta().get("theme", "light")
        self.set_colors()

        self.sort_column = None
        self.sort_reverse = False

        self.title("Password Manager")
        self.geometry("950x650")

        init_db()
        self.create_widgets()
        self.apply_theme()
        self.refresh_list()

    def set_colors(self):
        if self.theme == "light":
            self.colors = {
                "bg": "#F7F8FA",
                "fg": "#212121",
                "panel": "#ffffff",
                "entry": "#ffffff",
                "btn_bg": "#e7eaf0",
                "btn_fg": "#222",
                "btn_active": "#2196f3",
                "border": "#2196f3",
                "link": "#0645AD",
                "table_bg": "#ffffff",      # чуть светлее панели в светлой теме
                "table_fg": "#222",
                "sel_bg": "#b2cdfd"
            }
        else:
            self.colors = {
                "bg": "#141414",
                "fg": "#eaeaea",
                "panel": "#222222",
                "entry": "#2b2b2b",
                "btn_bg": "#2b2b2b",
                "btn_fg": "#eaeaea",
                "btn_active": "#64B5F6",
                "border": "#64B5F6",
                "link": "#64B5F6",
                "table_bg": "#2e2e2e",
                "table_fg": "#eaeaea",
                "sel_bg": "#404bb2"
            }

    def apply_theme(self):
        self.configure(bg=self.colors["bg"])
        # Некоторые виджеты создаются позже; защитимся проверкой hasattr
        for name in ("top_frame", "search_frame", "buttons_frame", "table_frame", "bottom_frame", "footer_frame"):
            w = getattr(self, name, None)
            if w:
                try:
                    w.configure(bg=self.colors["bg"])
                except Exception:
                    pass

        if hasattr(self, "title_label"):
            self.title_label.configure(bg=self.colors["bg"], fg=self.colors["fg"])
        if hasattr(self, "search_entry"):
            self.search_entry.configure(bg=self.colors["entry"], fg=self.colors["fg"], insertbackground=self.colors["fg"])

        # Кнопки
        for btn in getattr(self, "all_buttons", []):
            try:
                btn.configure(bg=self.colors["btn_bg"], fg=self.colors["btn_fg"], activebackground=self.colors["btn_active"])
            except Exception:
                pass

        # Treeview styling
        style = ttk.Style()
        style.theme_use('clam')
        style.configure("Treeview",
                        background=self.colors["table_bg"],
                        fieldbackground=self.colors["table_bg"],
                        foreground=self.colors["table_fg"],
                        bordercolor=self.colors["border"],
                        borderwidth=1)
        style.configure("Treeview.Heading",
                        background=self.colors["btn_bg"],
                        foreground=self.colors["btn_fg"],
                        relief="flat")
        style.map("Treeview",
                  background=[('selected', self.colors["sel_bg"])],
                  foreground=[('selected', self.colors["table_fg"])])

        if hasattr(self, "tree"):
            try:
                self.tree.configure(style="Treeview")
            except Exception:
                pass

        if hasattr(self, "footer_label"):
            self.footer_label.configure(bg=self.colors["bg"], fg=self.colors["fg"])
        if hasattr(self, "link"):
            self.link.configure(bg=self.colors["bg"], fg=self.colors["link"])

    def toggle_theme(self):
        self.theme = "dark" if self.theme == "light" else "light"
        meta = load_meta()
        if not isinstance(meta, dict):
            meta = {}
        meta["theme"] = self.theme
        save_meta(meta)
        self.set_colors()
        self.apply_theme()

    def create_widgets(self):
        # список всех кнопок, чтобы обещать единый стиль
        self.all_buttons = []

        # Top frame (логотип + заголовок + кнопка смены темы)
        self.top_frame = tk.Frame(self, bg=self.colors["bg"])
        self.top_frame.pack(fill=tk.X, pady=5, padx=8)

        logo_path = os.path.join(APP_DIR, "resources", "logo_light.jpg")
        if os.path.isfile(logo_path):
            try:
                self.logo_img = tk.PhotoImage(file=logo_path)
                logo_label = tk.Label(self.top_frame, image=self.logo_img, bg=self.colors["bg"])
                logo_label.pack(side=tk.LEFT, padx=(0,6))
            except Exception:
                tk.Label(self.top_frame, text="🔑", font=("Segoe UI", 18), bg=self.colors["bg"], fg=self.colors["fg"]).pack(side=tk.LEFT, padx=(0,6))
        else:
            tk.Label(self.top_frame, text="🔑", font=("Segoe UI", 18), bg=self.colors["bg"], fg=self.colors["fg"]).pack(side=tk.LEFT, padx=(0,6))

        self.title_label = tk.Label(self.top_frame, text="Password Manager", font=("Segoe UI", 16, "bold"),
                                    bg=self.colors["bg"], fg=self.colors["fg"])
        self.title_label.pack(side=tk.LEFT)

        # Убираем лишнюю кнопку "добавить" в заголовке — оставляем её только в панели ниже (по твоему пожеланию)
        self.theme_btn = tk.Button(self.top_frame, text="🌙", command=self.toggle_theme)
        self.theme_btn.pack(side=tk.RIGHT, padx=10)
        self.all_buttons.append(self.theme_btn)

        # Search row
        self.search_frame = tk.Frame(self, bg=self.colors["bg"])
        self.search_frame.pack(fill=tk.X, padx=8, pady=5)

        self.search_var = tk.StringVar()
        self.search_entry = tk.Entry(self.search_frame, textvariable=self.search_var,
                                     bg=self.colors["entry"], fg=self.colors["fg"], insertbackground=self.colors["fg"])
        self.search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(5,0))
        self.search_entry.bind("<Return>", lambda e: self.search())

        self.search_btn = tk.Button(self.search_frame, text="поиск", command=self.search)
        self.search_btn.pack(side=tk.LEFT, padx=4)
        self.all_buttons.append(self.search_btn)

        self.cancel_btn = tk.Button(self.search_frame, text="Cancel",
                                    command=lambda: (self.search_var.set(""), self.refresh_list()),
                                    bg=self.colors["bg"], fg="#2196f3", bd=0, activebackground=self.colors["bg"])
        self.cancel_btn.pack(side=tk.LEFT, padx=5)
        self.all_buttons.append(self.cancel_btn)

        # Buttons ("tiles") - оставляем здесь одну кнопку "Добавить"
        self.buttons_frame = tk.Frame(self, bg=self.colors["bg"])
        self.buttons_frame.pack(fill=tk.X, padx=8, pady=5)

        # каждая запись — (label_text, command_callable)
        btn_data = [
            ("➕\nДобавить", self.add_choice),
            ("🔐\nШифрование", self.change_master_password),
            ("🚀\nподелиться", lambda: self.share_import_choice(default_action="export")),
            ("📥\nполучить", lambda: self.share_import_choice(default_action="import")),
            ("💾\nБэкап", backup_db_file),
        ]
        self.func_buttons = []
        for text, cmd in btn_data:
            b = tk.Button(self.buttons_frame, text=f"{text}", width=12, command=cmd)
            b.pack(side=tk.LEFT, padx=5)
            self.func_buttons.append(b)
            self.all_buttons.append(b)

        # Table frame
        self.table_frame = tk.Frame(self, bg=self.colors["bg"])
        self.table_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=5)

        cols = ("id", "service", "category", "created_at")
        self.tree = ttk.Treeview(self.table_frame, columns=cols, show="headings", height=15, style="Treeview")
        headings = {"id": "ID", "service": "Сервис", "category": "Категория", "created_at": "Дата"}
        for col in cols:
            # назначаем команду сортировки при клике на заголовок
            self.tree.heading(col, text=headings[col], command=lambda c=col: self.sort_by(c))
            self.tree.column(col, width=(80 if col == "id" else 240 if col == "service" else 150), anchor=tk.W)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        vsb = ttk.Scrollbar(self.table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=vsb.set)

        # Context menu
        self.action_menu = tk.Menu(self, tearoff=0)
        self.action_menu.add_command(label="Показать", command=self.show_selected_password)
        self.action_menu.add_command(label="Копировать", command=self.copy_selected_password)
        self.action_menu.add_command(label="Изменить", command=self.update_selected)
        self.action_menu.add_command(label="Удалить", command=self.delete_selected)
        self.tree.bind("<Button-3>", self.tree_dropdown)

        # double click and Enter => show
        self.tree.bind("<Double-1>", lambda e: self.show_selected_password())
        self.tree.bind("<Return>", lambda e: self.show_selected_password())

        # Bottom frame
        self.bottom_frame = tk.Frame(self, bg=self.colors["bg"])
        self.bottom_frame.pack(fill=tk.X, padx=8, pady=(5,12))

        self.refresh_btn = tk.Button(self.bottom_frame, text="Обновить", width=15, command=self.refresh_list)
        self.refresh_btn.pack(side=tk.LEFT)
        self.all_buttons.append(self.refresh_btn)

        self.clear_btn = tk.Button(self.bottom_frame, text="Очистить всё", width=15,
                                   command=lambda: (delete_all_passwords(confirm_dialog=True), self.refresh_list()))
        self.clear_btn.pack(side=tk.RIGHT)
        self.all_buttons.append(self.clear_btn)

        # Footer
        self.footer_frame = tk.Frame(self, bg=self.colors["bg"])
        self.footer_frame.pack(fill=tk.X, side=tk.BOTTOM, anchor="se", padx=10, pady=(0, 5))

        self.link = tk.Label(self.footer_frame, text="напишите нам", font=("Segoe UI", 8, "underline"),
                             fg=self.colors["link"], cursor="hand2", bg=self.colors["bg"])
        self.link.bind("<Button-1>", lambda e: webbrowser.open_new("https://t.me/Olesya939"))
        self.link.pack(side=tk.RIGHT)

        self.footer_label = tk.Label(self.footer_frame, text="Сделано для души\nЕсли возникли какие-то неудобства ",
                                     font=("Segoe UI", 8), fg=self.colors["fg"], bg=self.colors["bg"], justify="right", anchor="e")
        self.footer_label.pack(side=tk.RIGHT)

    # ------ GUI Actions ------
    def tree_dropdown(self, event):
        item_id = self.tree.identify_row(event.y)
        if item_id:
            self.tree.selection_set(item_id)
            try:
                self.action_menu.tk_popup(event.x_root, event.y_root)
            finally:
                self.action_menu.grab_release()

    def add_choice(self):
        # да — вручную, нет — сгенерировать
        res = messagebox.askyesno("Добавить", "Добавить вручную? (Да — вручную, Нет — сгенерировать)")
        if res:
            self.add_manual()
        else:
            self.add_generate()

    def add_manual(self):
        svc = simpledialog.askstring("Сервис", "Название сервиса:")
        if not svc:
            return
        pwd = simpledialog.askstring("Пароль", "Введите пароль:", show="*")
        if not pwd:
            return
        cat = simpledialog.askstring("Категория", "Категория (опционально):")
        save_password(svc, pwd, self.cipher, category=cat)
        messagebox.showinfo("Сохранено", "Пароль сохранён.")
        self.refresh_list()

    def add_generate(self):
        svc = simpledialog.askstring("Сервис", "Название сервиса:")
        if not svc:
            return
        length = simpledialog.askinteger("Длина", "Длина пароля:", initialvalue=16, minvalue=4, maxvalue=256)
        if not length:
            return
        use_lower = messagebox.askyesno("Опции", "Использовать строчные буквы?")
        use_upper = messagebox.askyesno("Опции", "Использовать ПРОПИСНЫЕ буквы?")
        use_digits = messagebox.askyesno("Опции", "Добавить цифры?")
        use_specials = messagebox.askyesno("Опции", "Добавить спецсимволы?")
        if not any([use_lower, use_upper, use_digits, use_specials]):
            messagebox.showerror("Ошибка", "Нужно выбрать хотя бы один тип символов.")
            return
        pwd = generate_password(length, use_lower, use_upper, use_digits, use_specials)
        save_password(svc, pwd, self.cipher)
        messagebox.showinfo("Сгенерировано", f"Пароль для {svc}:\n{pwd}")
        self.refresh_list()

    def show_selected_password(self):
        sel = self.tree.selection()
        if not sel:
            return
        id_ = self.tree.item(sel[0])["values"][0]
        svc, pwd = get_by_id(id_, self.cipher)
        if svc is None:
            messagebox.showerror("Ошибка", "Не удалось получить пароль")
            return
        messagebox.showinfo(svc, f"Пароль: {pwd}")

    def copy_selected_password(self):
        sel = self.tree.selection()
        if not sel:
            return
        id_ = self.tree.item(sel[0])["values"][0]
        svc, pwd = get_by_id(id_, self.cipher)
        if svc is None:
            messagebox.showerror("Ошибка", "Не удалось получить пароль")
            return
        if try_copy_to_clipboard(pwd):
            messagebox.showinfo("Скопировано", "Пароль скопирован в буфер обмена.")
        else:
            messagebox.showwarning("Буфер", "Не удалось скопировать в буфер обмена.")

    def update_selected(self):
        sel = self.tree.selection()
        if not sel:
            return
        id_ = self.tree.item(sel[0])["values"][0]
        new_pwd = simpledialog.askstring("Новый пароль", "Введите новый пароль:", show="*")
        if new_pwd:
            update_password_by_id(id_, new_pwd, self.cipher)
            self.refresh_list()

    def delete_selected(self):
        sel = self.tree.selection()
        if not sel:
            return
        id_ = self.tree.item(sel[0])["values"][0]
        if messagebox.askyesno("Удаление", "Удалить выбранный пароль?"):
            delete_password_by_id(id_)
            self.refresh_list()

    def sort_by(self, col):
        # переключатель порядка
        self.sort_reverse = not self.sort_reverse if self.sort_column == col else False
        self.sort_column = col
        self.refresh_list()

    def refresh_list(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        data = get_all_passwords(self.cipher, order_desc=not self.sort_reverse)
        if self.sort_column:
            data.sort(key=lambda x: str(x.get(self.sort_column, "")), reverse=self.sort_reverse)
        for row in data:
            self.tree.insert("", "end", values=(row["id"], row["service"], row["category"] or "", row["created_at"]))

    def search(self):
        term = self.search_var.get().strip()
        if not term:
            self.refresh_list()
            return
        data = get_by_query(term, self.cipher)
        for i in self.tree.get_children():
            self.tree.delete(i)
        for row in data:
            self.tree.insert("", "end", values=(row["id"], row["service"], row["category"] or "", row["created_at"]))

    def share_import_choice(self, default_action: Optional[str]=None):
        """Объединённая кнопка: экспорт/импорт."""
        def do_export():
            fp = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON files","*.json")], initialdir=APP_DIR)
            if fp:
                export_passwords_to_file(self.cipher, fp)

        def do_import():
            fp = filedialog.askopenfilename(filetypes=[("JSON files","*.json")], initialdir=APP_DIR)
            if fp:
                import_passwords_from_file(self.cipher, fp)
                self.refresh_list()

        if default_action == "export":
            do_export()
            return
        if default_action == "import":
            do_import()
            return

        # спрашиваем
        res = messagebox.askyesno("Экспорт/Импорт", "Экспортировать? (Да — экспорт, Нет — импорт)")
        if res:
            do_export()
        else:
            do_import()

    def change_master_password(self):
        new_cipher = reencrypt_all_passwords(self.cipher)
        if new_cipher is not None:
            self.cipher = new_cipher

# ---------------- Run ----------------
def main():
    cipher = setup_master_password_flow()
    app = PasswordManagerApp(cipher)
    app.mainloop()

if __name__ == "__main__":
    main()
