import os
import sqlite3
import webbrowser
from datetime import datetime, date, timedelta
from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.button import Button
from kivy.uix.scrollview import ScrollView
from kivy.uix.screenmanager import ScreenManager, Screen, SlideTransition
from kivy.uix.spinner import Spinner
from kivy.uix.popup import Popup
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.image import Image
from kivy.graphics import Color, Rectangle, Line
from kivy.core.window import Window
import fitz  # PyMuPDF
from io import BytesIO
from kivy.core.image import Image as CoreImage
import hashlib

# Color palette
PALETTE = {
    "header": (0.796, 0.667, 0.796, 1),
    "background": (1.000, 0.957, 0.969, 1),
    "table_header": (1.000, 0.804, 0.804, 1),
    "green": (0.467, 0.867, 0.467, 1),
    "blue": (0.459, 0.835, 0.973, 1),
    "red": (1.000, 0.412, 0.380, 1),
    "yellow": (0.992, 0.992, 0.588, 1),
    "gray": (0.827, 0.827, 0.827, 1),
    "orange": (1.000, 0.702, 0.278, 1),
    "border": (0.2, 0.2, 0.2, 1),
}

Window.clearcolor = PALETTE["background"]

# Hardcoded admin credentials
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "administration"


def draw_bg(widget, rgba):
    with widget.canvas.before:
        Color(*rgba)
        rect = Rectangle(pos=widget.pos, size=widget.size)

    def update_bg(_inst, _val):
        rect.pos = widget.pos
        rect.size = widget.size

    widget.bind(pos=update_bg, size=update_bg)


def draw_border(widget, rgba=PALETTE["border"], width=1.5):
    def update_border(_inst, _val=None):
        widget.canvas.after.clear()
        with widget.canvas.after:
            Color(*rgba)
            Line(rectangle=(widget.x, widget.y, widget.width, widget.height), width=width)

    widget.bind(pos=update_border, size=update_border)
    update_border(widget)


def style_container(widget, fill, border=PALETTE["border"], width=1.5):
    draw_bg(widget, fill)
    draw_border(widget, border, width)


def style_button(btn, fill, text_color=(1, 1, 1, 1), border=PALETTE["border"], width=1.5):
    btn.background_normal = ""
    btn.background_color = fill
    btn.color = text_color
    draw_border(btn, border, width)


def hash_password(password):
    """Hash password using SHA256"""
    return hashlib.sha256(password.encode()).hexdigest()


def parse_dob_iso(text):
    try:
        return datetime.strptime(text.strip(), "%Y-%m-%d").date()
    except Exception:
        return None


def parse_dob_mdy(text):
    try:
        return datetime.strptime(text.strip(), "%m %d, %Y").date()
    except Exception:
        return None


def normalize_dob_to_iso(text):
    if not text:
        return None
    d = parse_dob_iso(text) or parse_dob_mdy(text)
    return d.strftime("%Y-%m-%d") if d else None


def calc_age_from_iso(iso_str):
    if not iso_str:
        return None
    dob = parse_dob_iso(iso_str)
    if not dob:
        return None
    today = date.today()
    years = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    return max(years, 0)


def today_str():
    return datetime.now().strftime("%Y-%m-%d")


# ---------------- DB ----------------
class DB:
    def __init__(self):
        self.conn = sqlite3.connect("applications.db")
        self.cur = self.conn.cursor()
        self.create()

    def create(self):
        # Users table
        self.cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                created_at TEXT
            )
        """)

        # Applicants table
        self.cur.execute("""
            CREATE TABLE IF NOT EXISTS applicants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fname TEXT NOT NULL,
                lname TEXT NOT NULL,
                dob TEXT,
                gender TEXT,
                email TEXT UNIQUE NOT NULL,
                phone TEXT,
                position TEXT,
                experience INTEGER,
                education TEXT,
                resume_path TEXT,
                status TEXT DEFAULT 'Pending',
                application_date TEXT,
                status_date TEXT,
                deleted_at TEXT
            )
        """)

        # Auto-migrate if column missing
        try:
            self.cur.execute("SELECT deleted_at FROM applicants LIMIT 1")
        except sqlite3.OperationalError:
            self.cur.execute("ALTER TABLE applicants ADD COLUMN deleted_at TEXT")

        self.conn.commit()

    # User methods
    def register_user(self, username, password):
        """Register a new user"""
        try:
            hashed_pw = hash_password(password)
            self.cur.execute("INSERT INTO users (username, password, created_at) VALUES (?, ?, ?)",
                             (username, hashed_pw, today_str()))
            self.conn.commit()
            return True, "Registration successful!"
        except sqlite3.IntegrityError:
            return False, "Username already exists!"
        except Exception as e:
            return False, f"Error: {e}"

    def verify_user(self, username, password):
        """Verify user credentials"""
        # Check hardcoded admin first
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            return True, "admin"

        # Check database users
        hashed_pw = hash_password(password)
        self.cur.execute("SELECT username FROM users WHERE username=? AND password=?", (username, hashed_pw))
        result = self.cur.fetchone()
        if result:
            return True, result[0]
        return False, None

    # Applicant methods
    def add(self, data):
        self.cur.execute("""
            INSERT INTO applicants
            (fname, lname, dob, gender, email, phone, position, experience, education, resume_path, status, application_date, status_date, deleted_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            data["fname"], data["lname"], data["dob"], data["gender"], data["email"], data["phone"],
            data["position"], data["experience"], data["education"], data["resume_path"],
            data.get("status", "Pending"), data["application_date"], data["status_date"], None
        ))
        self.conn.commit()
        return self.cur.lastrowid

    def update(self, id_, data):
        self.cur.execute("""
            UPDATE applicants
            SET fname=?, lname=?, dob=?, gender=?, email=?, phone=?, position=?, experience=?,
                education=?, resume_path=?, status=?, application_date=?, status_date=?, deleted_at=?
            WHERE id=?
        """, (
            data["fname"], data["lname"], data["dob"], data["gender"], data["email"], data["phone"],
            data["position"], data["experience"], data["education"], data["resume_path"],
            data["status"], data["application_date"], data["status_date"], data.get("deleted_at"), id_
        ))
        self.conn.commit()

    def soft_delete(self, id_):
        self.cur.execute("UPDATE applicants SET deleted_at=? WHERE id=?", (today_str(), id_))
        self.conn.commit()

    def purge_expired(self):
        cutoff = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
        self.cur.execute("DELETE FROM applicants WHERE deleted_at IS NOT NULL AND deleted_at < ?", (cutoff,))
        self.conn.commit()

    def get_all(self):
        self.cur.execute("SELECT * FROM applicants WHERE deleted_at IS NULL ORDER BY id DESC")
        return self.cur.fetchall()

    def get_deleted(self):
        self.cur.execute("SELECT * FROM applicants WHERE deleted_at IS NOT NULL ORDER BY id DESC")
        return self.cur.fetchall()

    def get_by_id(self, id_):
        self.cur.execute("SELECT * FROM applicants WHERE id=?", (id_,))
        return self.cur.fetchone()

    def close(self):
        self.conn.close()


# ---------------- LoginScreen ----------------
class LoginScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.db = None
        self.username_input = None
        self.password_input = None
        self.status_label = None

        root = BoxLayout(orientation="vertical", padding=50, spacing=20)

        # Spacer
        root.add_widget(Label(size_hint=(1, 0.2)))

        # Login container
        login_container = BoxLayout(orientation="vertical", size_hint=(None, None),
                                    size=(400, 500), pos_hint={'center_x': 0.5})
        style_container(login_container, (1, 1, 1, 1), width=2)

        # Title
        title = Label(text="Application Management System",
                      font_size='28sp', bold=True, color=(0.8, 0.67, 0.8, 1),
                      size_hint=(1, 0.15))
        login_container.add_widget(title)

        subtitle = Label(text="Login", font_size='20sp',
                         color=(0.2, 0.2, 0.2, 1), size_hint=(1, 0.1))
        login_container.add_widget(subtitle)

        # Form
        form_grid = GridLayout(cols=1, spacing=15, padding=30, size_hint=(1, 0.5))

        # Username
        form_grid.add_widget(Label(text="Username:", color=(0.2, 0.2, 0.2, 1),
                                   size_hint=(1, None), height=30, halign='left'))
        self.username_input = TextInput(multiline=False, size_hint=(1, None), height=40,
                                        background_color=(0.95, 0.95, 0.95, 1))
        form_grid.add_widget(self.username_input)

        # Password
        form_grid.add_widget(Label(text="Password:", color=(0.2, 0.2, 0.2, 1),
                                   size_hint=(1, None), height=30, halign='left'))
        self.password_input = TextInput(multiline=False, password=True, size_hint=(1, None), height=40,
                                        background_color=(0.95, 0.95, 0.95, 1))
        self.password_input.bind(on_text_validate=self.login)
        form_grid.add_widget(self.password_input)

        login_container.add_widget(form_grid)

        # Status label
        self.status_label = Label(text="", color=(1, 0, 0, 1), size_hint=(1, 0.08))
        login_container.add_widget(self.status_label)

        # Buttons
        btn_layout = BoxLayout(orientation="vertical", spacing=10, padding=20, size_hint=(1, 0.17))

        login_btn = Button(text="Login", bold=True, size_hint=(1, None), height=50)
        style_button(login_btn, PALETTE["blue"])
        login_btn.bind(on_press=self.login)
        btn_layout.add_widget(login_btn)

        register_link = Button(text="Don't have an account? Register here",
                               background_color=(0, 0, 0, 0), color=PALETTE["orange"],
                               size_hint=(1, None), height=30)
        register_link.bind(on_press=self.go_to_register)
        btn_layout.add_widget(register_link)

        login_container.add_widget(btn_layout)
        root.add_widget(login_container)

        # Spacer
        root.add_widget(Label(size_hint=(1, 0.2)))

        self.add_widget(root)

    def on_enter(self, *_args):
        if not self.db:
            self.db = DB()
        self.username_input.text = ""
        self.password_input.text = ""
        self.status_label.text = ""

    def login(self, _instance=None):
        username = self.username_input.text.strip()
        password = self.password_input.text.strip()

        if not username or not password:
            self.status_label.text = "Please enter username and password"
            return

        success, user = self.db.verify_user(username, password)
        if success:
            self.status_label.text = ""
            # Pass database to main screen
            main_screen = self.manager.get_screen("main")
            main_screen.db = self.db
            main_screen.current_user = user
            self.manager.current = "main"
        else:
            self.status_label.text = "Invalid username or password"

    def go_to_register(self, _instance):
        register_screen = self.manager.get_screen("register")
        register_screen.db = self.db
        self.manager.transition = SlideTransition(direction="left")
        self.manager.current = "register"


# ---------------- RegisterScreen ----------------
class RegisterScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.db = None
        self.username_input = None
        self.password_input = None
        self.confirm_password_input = None
        self.status_label = None

        root = BoxLayout(orientation="vertical", padding=50, spacing=20)

        # Spacer
        root.add_widget(Label(size_hint=(1, 0.15)))

        # Register container
        register_container = BoxLayout(orientation="vertical", size_hint=(None, None),
                                       size=(400, 600), pos_hint={'center_x': 0.5})
        style_container(register_container, (1, 1, 1, 1), width=2)

        # Title
        title = Label(text="Create Account",
                      font_size='28sp', bold=True, color=(0.8, 0.67, 0.8, 1),
                      size_hint=(1, 0.12))
        register_container.add_widget(title)

        subtitle = Label(text="Register new user", font_size='18sp',
                         color=(0.2, 0.2, 0.2, 1), size_hint=(1, 0.08))
        register_container.add_widget(subtitle)

        # Form
        form_grid = GridLayout(cols=1, spacing=15, padding=30, size_hint=(1, 0.5))

        # Username
        form_grid.add_widget(Label(text="Username:", color=(0.2, 0.2, 0.2, 1),
                                   size_hint=(1, None), height=30, halign='left'))
        self.username_input = TextInput(multiline=False, size_hint=(1, None), height=40,
                                        background_color=(0.95, 0.95, 0.95, 1))
        form_grid.add_widget(self.username_input)

        # Password
        form_grid.add_widget(Label(text="Password:", color=(0.2, 0.2, 0.2, 1),
                                   size_hint=(1, None), height=30, halign='left'))
        self.password_input = TextInput(multiline=False, password=True, size_hint=(1, None), height=40,
                                        background_color=(0.95, 0.95, 0.95, 1))
        form_grid.add_widget(self.password_input)

        # Confirm Password
        form_grid.add_widget(Label(text="Confirm Password:", color=(0.2, 0.2, 0.2, 1),
                                   size_hint=(1, None), height=30, halign='left'))
        self.confirm_password_input = TextInput(multiline=False, password=True, size_hint=(1, None), height=40,
                                                background_color=(0.95, 0.95, 0.95, 1))
        self.confirm_password_input.bind(on_text_validate=self.register)
        form_grid.add_widget(self.confirm_password_input)

        register_container.add_widget(form_grid)

        # Status label
        self.status_label = Label(text="", size_hint=(1, 0.1), color=(1, 0, 0, 1))
        register_container.add_widget(self.status_label)

        # Buttons
        btn_layout = BoxLayout(orientation="vertical", spacing=10, padding=20, size_hint=(1, 0.2))

        register_btn = Button(text="Register", bold=True, size_hint=(1, None), height=50)
        style_button(register_btn, PALETTE["green"])
        register_btn.bind(on_press=self.register)
        btn_layout.add_widget(register_btn)

        back_link = Button(text="Already have an account? Login here",
                           background_color=(0, 0, 0, 0), color=PALETTE["blue"],
                           size_hint=(1, None), height=30)
        back_link.bind(on_press=self.go_to_login)
        btn_layout.add_widget(back_link)

        register_container.add_widget(btn_layout)
        root.add_widget(register_container)

        # Spacer
        root.add_widget(Label(size_hint=(1, 0.15)))

        self.add_widget(root)

    def register(self, _instance=None):
        username = self.username_input.text.strip()
        password = self.password_input.text.strip()
        confirm_password = self.confirm_password_input.text.strip()

        if not username or not password or not confirm_password:
            self.status_label.text = "All fields are required"
            self.status_label.color = (1, 0, 0, 1)
            return

        if len(username) < 3:
            self.status_label.text = "Username must be at least 3 characters"
            self.status_label.color = (1, 0, 0, 1)
            return

        if len(password) < 6:
            self.status_label.text = "Password must be at least 6 characters"
            self.status_label.color = (1, 0, 0, 1)
            return

        if password != confirm_password:
            self.status_label.text = "Passwords do not match"
            self.status_label.color = (1, 0, 0, 1)
            return

        if username.lower() == ADMIN_USERNAME.lower():
            self.status_label.text = "This username is reserved"
            self.status_label.color = (1, 0, 0, 1)
            return

        success, message = self.db.register_user(username, password)
        if success:
            self.status_label.text = message
            self.status_label.color = (0, 0.7, 0, 1)
            # Clear fields
            self.username_input.text = ""
            self.password_input.text = ""
            self.confirm_password_input.text = ""
            # Go to login after 1 second
            from kivy.clock import Clock
            Clock.schedule_once(lambda dt: self.go_to_login(None), 1.5)
        else:
            self.status_label.text = message
            self.status_label.color = (1, 0, 0, 1)

    def go_to_login(self, _instance):
        self.manager.transition = SlideTransition(direction="right")
        self.manager.current = "login"


# ---------------- MainScreen ----------------
class MainScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.db = None
        self.current_user = None
        self.inputs = {}
        self.table_layout = None
        self.status_bar = None
        self.selected_id = None
        self.sort_spinner = None
        self.current_sort = "All"
        self.user_label = None

        root = BoxLayout(orientation="vertical")

        # Header with user info and logout
        header_container = BoxLayout(orientation="horizontal", size_hint=(1, 0.12))
        style_container(header_container, PALETTE["header"], width=2)

        header_title = Label(text="Application Management System",
                             font_size="32sp", bold=True, color=(1, 1, 1, 1),
                             size_hint=(0.7, 1))
        header_container.add_widget(header_title)

        user_box = BoxLayout(orientation="vertical", size_hint=(0.3, 1), padding=10)
        self.user_label = Label(text="User: ", font_size='14sp', color=(1, 1, 1, 1),
                                size_hint=(1, 0.5), halign='right')
        self.user_label.bind(size=lambda inst, val: setattr(inst, "text_size", val))

        logout_btn = Button(text="Logout", size_hint=(1, 0.5), bold=True)
        style_button(logout_btn, PALETTE["red"], width=1)
        logout_btn.bind(on_press=self.logout)

        user_box.add_widget(self.user_label)
        user_box.add_widget(logout_btn)
        header_container.add_widget(user_box)

        root.add_widget(header_container)

        # Form section
        form_container = BoxLayout(orientation="vertical", padding=20, spacing=15, size_hint=(1, 0.42))
        style_container(form_container, (1, 1, 1, 1), width=1.5)
        form_grid = GridLayout(cols=4, spacing=10, size_hint=(1, 1))

        def add_field(label_text, widget):
            lbl = Label(text=label_text, color=(0.15, 0.15, 0.15, 1), size_hint_x=0.25)
            form_grid.add_widget(lbl)
            form_grid.add_widget(widget)

        self.inputs["fname"] = TextInput(multiline=False)
        add_field("First Name", self.inputs["fname"])
        self.inputs["lname"] = TextInput(multiline=False)
        add_field("Last Name", self.inputs["lname"])
        self.inputs["dob"] = TextInput(multiline=False, hint_text="MM DD, YYYY or YYYY-MM-DD")
        add_field("Birth date", self.inputs["dob"])
        self.inputs["gender"] = Spinner(text="Select gender",
                                        values=("Male", "Female", "Non-binary", "Prefer not to say"))
        add_field("Gender", self.inputs["gender"])
        self.inputs["email"] = TextInput(multiline=False)
        add_field("Email", self.inputs["email"])
        self.inputs["phone"] = TextInput(multiline=False)
        add_field("Phone No", self.inputs["phone"])
        self.inputs["position"] = TextInput(multiline=False)
        add_field("Position Applied For", self.inputs["position"])
        self.inputs["experience"] = TextInput(multiline=False, hint_text="years")
        add_field("Work Experience", self.inputs["experience"])
        self.inputs["education"] = TextInput(multiline=False)
        add_field("Education", self.inputs["education"])

        resume_box = BoxLayout(orientation="horizontal", spacing=8, size_hint_x=0.75)
        self.inputs["resume_path"] = TextInput(multiline=False, hint_text="Select a PDF")
        pick_btn = Button(text="Choose PDF")
        style_button(pick_btn, PALETTE["orange"])
        pick_btn.bind(on_press=self.open_filechooser_popup)

        open_btn = Button(text="Open")
        style_button(open_btn, PALETTE["blue"])
        open_btn.bind(on_press=lambda _i: self.open_resume(self.inputs["resume_path"].text))

        resume_box.add_widget(self.inputs["resume_path"])
        resume_box.add_widget(pick_btn)
        resume_box.add_widget(open_btn)
        add_field("Resume (PDF)", resume_box)

        form_container.add_widget(form_grid)
        root.add_widget(form_container)

        # Buttons section
        btn_bar = BoxLayout(orientation="horizontal", size_hint=(1, 0.08), spacing=10, padding=[20, 5])
        style_container(btn_bar, (1, 1, 1, 1), width=1.5)

        add_btn = Button(text="ADD APPLICANT", bold=True)
        style_button(add_btn, PALETTE["green"])
        add_btn.bind(on_press=self.add_applicant)

        update_btn = Button(text="UPDATE FORM", bold=True)
        style_button(update_btn, PALETTE["blue"])
        update_btn.bind(on_press=self.update_applicant)

        delete_btn = Button(text="DELETE FORM", bold=True)
        style_button(delete_btn, PALETTE["red"])
        delete_btn.bind(on_press=self.delete_applicant)

        clear_btn = Button(text="CLEAR FORM", bold=True)
        style_button(clear_btn, PALETTE["gray"])
        clear_btn.bind(on_press=lambda _i: self.clear_form())

        btn_bar.add_widget(add_btn)
        btn_bar.add_widget(update_btn)
        btn_bar.add_widget(delete_btn)
        btn_bar.add_widget(clear_btn)
        root.add_widget(btn_bar)

        # Table section
        table_container = BoxLayout(orientation="vertical", size_hint=(1, 0.30), padding=20, spacing=8)
        style_container(table_container, (1, 1, 1, 1), width=1.5)

        sort_bar = BoxLayout(orientation="horizontal", size_hint=(1, None), height=40, spacing=10, padding=[0, 5])
        sort_label = Label(text="Sort:", color=(0.15, 0.15, 0.15, 1), size_hint_x=0.1, halign="right")
        sort_label.bind(size=lambda inst, val: setattr(inst, "text_size", val))

        self.sort_spinner = Spinner(
            text="All",
            values=("All", "Pending", "To Interview", "Interviewed", "Hired", "Rejected", "Recycle Bin"),
            size_hint_x=0.2,
            background_color=(1, 1, 1, 1),
            color=(0, 0, 0, 1)
        )
        self.sort_spinner.bind(text=self.on_sort_change)

        sort_bar.add_widget(sort_label)
        sort_bar.add_widget(self.sort_spinner)
        sort_bar.add_widget(Label(size_hint_x=0.7))
        table_container.add_widget(sort_bar)

        self.header_grid = GridLayout(cols=6, size_hint=(1, None), height=40, spacing=2)
        table_container.add_widget(self.header_grid)

        scroll = ScrollView(size_hint=(1, 1))
        self.table_layout = GridLayout(cols=6, spacing=2, size_hint_y=None)
        self.table_layout.bind(minimum_height=self.table_layout.setter("height"))
        scroll.add_widget(self.table_layout)
        table_container.add_widget(scroll)

        self.update_table_headers()
        root.add_widget(table_container)

        self.status_bar = Label(text="Ready - Click any row to load into form.",
                                size_hint=(1, 0.08), font_size="14sp", color=(1, 1, 1, 1))
        style_container(self.status_bar, PALETTE["header"], width=2)
        root.add_widget(self.status_bar)

        self.add_widget(root)

    def on_enter(self, *_args):
        if self.db:
            self.db.purge_expired()
            self.refresh_table()
            if self.current_user:
                self.user_label.text = f"User: {self.current_user}"

    def logout(self, _instance):
        self.manager.current = "login"

    def on_sort_change(self, _spinner, text):
        self.current_sort = text
        self.update_table_headers()
        self.refresh_table()

    def update_table_headers(self):
        self.header_grid.clear_widgets()

        if self.current_sort == "Recycle Bin":
            headers = ["Application No.", "Name", "Position Applied for", "Application date", "Resume/Action", "Status",
                       "Days Until Deletion"]
            self.header_grid.cols = 7
            self.table_layout.cols = 7
        else:
            headers = ["Application No.", "Name", "Position Applied for", "Application date", "Resume/Action", "Status"]
            self.header_grid.cols = 6
            self.table_layout.cols = 6

        for text in headers:
            h = Label(text=text, color=(1, 1, 1, 1), bold=True)
            style_container(h, PALETTE["table_header"], width=1.5)
            self.header_grid.add_widget(h)

    def delete_applicant(self, _instance):
        if not self.selected_id:
            self.status_bar.text = "✗ Select a row first."
            return
        self.db.soft_delete(self.selected_id)
        self.status_bar.text = f"✓ Applicant {self.selected_id} moved to Recycle Bin."
        self.clear_form()
        self.refresh_table()

    def refresh_table(self):
        self.table_layout.clear_widgets()

        if self.current_sort == "Recycle Bin":
            records = self.db.get_deleted()
        else:
            records = self.db.get_all()
            if self.current_sort != "All":
                records = [r for r in records if (r[11] or "Pending") == self.current_sort]

        for idx, row in enumerate(records):
            id_ = row[0]
            name = f"{row[1]} {row[2]}"
            position = row[7] or ""
            app_date = row[12] or ""
            status = row[11] or "Pending"
            deleted_at = row[14]
            row_bg = (0.98, 0.98, 0.98, 1) if idx % 2 == 0 else (0.92, 0.92, 0.92, 1)

            def add_cell(text, on_press=None, bg=row_bg, bold=False, color=(0.2, 0.2, 0.2, 1)):
                btn = Button(text=text, size_hint_y=None, height=40,
                             background_color=bg, color=color, background_normal="", bold=bold)
                btn.bind(size=lambda inst, val: setattr(inst, "text_size", val))
                draw_border(btn, rgba=PALETTE["border"], width=1.5)
                if on_press:
                    btn.bind(on_press=on_press)
                self.table_layout.add_widget(btn)

            def load_to_form(_btn, row_id=id_, row_data=row):
                self.selected_id = row_id
                self.inputs["fname"].text = row_data[1] or ""
                self.inputs["lname"].text = row_data[2] or ""
                self.inputs["dob"].text = row_data[3] or ""
                self.inputs["gender"].text = row_data[4] or "Select gender"
                self.inputs["email"].text = row_data[5] or ""
                self.inputs["phone"].text = row_data[6] or ""
                self.inputs["position"].text = row_data[7] or ""
                self.inputs["experience"].text = str(row_data[8] or "")
                self.inputs["education"].text = row_data[9] or ""
                self.inputs["resume_path"].text = row_data[10] or ""
                self.status_bar.text = f"✓ Loaded Applicant ID {row_id} into form."
                if row_data[10]:
                    self.open_resume(row_data[10])

            add_cell(str(id_), on_press=load_to_form)
            add_cell(name, on_press=load_to_form)
            add_cell(position, on_press=load_to_form)
            add_cell(app_date, on_press=load_to_form)

            if self.current_sort == "Recycle Bin":
                def restore_applicant(_btn, row_id=id_):
                    rec = self.db.get_by_id(row_id)
                    if rec:
                        payload = {
                            "fname": rec[1], "lname": rec[2], "dob": rec[3], "gender": rec[4],
                            "email": rec[5], "phone": rec[6], "position": rec[7], "experience": rec[8],
                            "education": rec[9], "resume_path": rec[10],
                            "status": rec[11],
                            "application_date": rec[12],
                            "status_date": rec[13],
                            "deleted_at": None
                        }
                        self.db.update(row_id, payload)
                        self.status_bar.text = f"✓ Applicant {row_id} restored."
                        self.refresh_table()

                add_cell("Restore", on_press=restore_applicant,
                         bg=PALETTE["green"], bold=True, color=(1, 1, 1, 1))
                add_cell(status, on_press=load_to_form)

                if deleted_at:
                    deleted_date = datetime.strptime(deleted_at, "%Y-%m-%d").date()
                    deletion_date = deleted_date + timedelta(days=30)
                    today = date.today()
                    days_left = (deletion_date - today).days

                    if days_left > 0:
                        days_text = f"{days_left} days"
                        days_color = (0.2, 0.2, 0.2, 1)
                        if days_left <= 7:
                            days_bg = PALETTE["red"]
                            days_color = (1, 1, 1, 1)
                        elif days_left <= 14:
                            days_bg = PALETTE["orange"]
                            days_color = (1, 1, 1, 1)
                        else:
                            days_bg = row_bg
                    else:
                        days_text = "Expired"
                        days_bg = PALETTE["red"]
                        days_color = (1, 1, 1, 1)
                else:
                    days_text = "N/A"
                    days_bg = row_bg
                    days_color = (0.2, 0.2, 0.2, 1)

                add_cell(days_text, on_press=load_to_form, bg=days_bg, color=days_color,
                         bold=(days_left <= 7 if deleted_at else False))
            else:
                def go_profile(_btn, row_id=id_):
                    profile = self.manager.get_screen("profile")
                    profile.db = self.db
                    profile.load_applicant(row_id)
                    self.manager.transition = SlideTransition(direction="left")
                    self.manager.current = "profile"

                add_cell("View here", on_press=go_profile,
                         bg=PALETTE["orange"], bold=True, color=(1, 1, 1, 1))
                add_cell(status, on_press=load_to_form)

    def open_filechooser_popup(self, _instance):
        chooser = FileChooserListView(filters=["*.pdf"], path=os.getcwd(), size_hint=(1, 1))
        content = BoxLayout(orientation="vertical", spacing=10, padding=10)
        content.add_widget(chooser)

        btn_row = BoxLayout(orientation="horizontal", spacing=10, size_hint=(1, None), height=50)
        select_btn = Button(text="Select PDF")
        style_button(select_btn, PALETTE["orange"])
        cancel_btn = Button(text="Cancel")
        style_button(cancel_btn, PALETTE["gray"])
        btn_row.add_widget(select_btn)
        btn_row.add_widget(cancel_btn)
        content.add_widget(btn_row)

        popup = Popup(title="Choose Resume PDF", content=content, size_hint=(0.9, 0.9), auto_dismiss=False)
        popup.open()

        def do_select(_i):
            if chooser.selection:
                self.inputs["resume_path"].text = chooser.selection[0]
            popup.dismiss()

        def do_cancel(_i):
            popup.dismiss()

        select_btn.bind(on_press=do_select)
        cancel_btn.bind(on_press=do_cancel)

    def open_resume(self, path):
        if path and os.path.exists(path):
            webbrowser.open(f"file://{os.path.abspath(path)}")
            self.status_bar.text = "Opened resume in default viewer."
        else:
            self.status_bar.text = "Resume path invalid or file not found."

    def add_applicant(self, _instance):
        data, err = self.get_form_data()
        if err:
            self.status_bar.text = f"✗ {err}"
            return
        try:
            new_id = self.db.add(data)
            self.status_bar.text = f"✓ Applicant added (ID {new_id}). Status set to Pending."
            self.clear_form()
            self.refresh_table()
        except sqlite3.IntegrityError:
            self.status_bar.text = "✗ Email already exists."
        except Exception as e:
            self.status_bar.text = f"✗ Error: {e}"

    def update_applicant(self, _instance):
        if not self.selected_id:
            self.status_bar.text = "✗ Select a row first."
            return
        data, err = self.get_form_data()
        if err:
            self.status_bar.text = f"✗ {err}"
            return
        rec = self.db.get_by_id(self.selected_id)
        data["status"] = rec[11] if rec else "Pending"
        data["application_date"] = rec[12] if rec else today_str()
        data["status_date"] = rec[13] if rec else today_str()
        data["deleted_at"] = rec[14] if rec else None
        self.db.update(self.selected_id, data)
        self.status_bar.text = f"✓ Applicant {self.selected_id} updated."
        self.refresh_table()

    def clear_form(self):
        for k, w in self.inputs.items():
            if isinstance(w, Spinner):
                w.text = "Select gender"
            else:
                w.text = ""
        self.selected_id = None
        self.status_bar.text = "Form cleared."

    def get_form_data(self):
        fname = self.inputs["fname"].text.strip()
        lname = self.inputs["lname"].text.strip()
        email = self.inputs["email"].text.strip()
        if not (fname and lname and email):
            return None, "First Name, Last Name, and Email are required."
        dob_iso = normalize_dob_to_iso(self.inputs["dob"].text.strip())
        if self.inputs["dob"].text and not dob_iso:
            return None, "Birth date must be MM DD, YYYY or YYYY-MM-DD."
        gender_text = self.inputs["gender"].text if self.inputs["gender"].text != "Select gender" else ""
        try:
            exp_years = int(self.inputs["experience"].text.strip()) if self.inputs["experience"].text.strip() else 0
        except ValueError:
            return None, "Work Experience must be a number."
        return {
            "fname": fname,
            "lname": lname,
            "dob": dob_iso,
            "gender": gender_text,
            "email": email,
            "phone": self.inputs["phone"].text.strip(),
            "position": self.inputs["position"].text.strip(),
            "experience": exp_years,
            "education": self.inputs["education"].text.strip(),
            "resume_path": self.inputs["resume_path"].text.strip(),
            "status": "Pending",
            "application_date": today_str(),
            "status_date": today_str(),
            "deleted_at": None,
        }, None


# ---------------- ProfileScreen ----------------
class ProfileScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.db = None
        self.current_id = None
        self.resume_path = ""
        self.name_header = None
        self.narrative_label = None
        self.pdf_pages = []
        self.current_page = 0
        self.pdf_image = None
        self.page_label = None

        root = BoxLayout(orientation="vertical", spacing=0)

        header = Label(text="Applicant Profile", size_hint=(1, 0.12), font_size="32sp", bold=True,
                       color=(1, 1, 1, 1))
        style_container(header, PALETTE["header"], width=2)
        root.add_widget(header)

        top = BoxLayout(orientation="horizontal", size_hint=(1, 0.30), padding=20, spacing=20)
        style_container(top, (1, 1, 1, 1), width=1.5)

        left = BoxLayout(orientation="vertical", spacing=10, size_hint_x=0.4)
        self.name_header = Label(text="Name", color=(0, 0, 0, 1), font_size="24sp", bold=True,
                                 size_hint=(1, None), height=40)
        left.add_widget(self.name_header)

        narrative_scroll = ScrollView(size_hint=(1, 1))
        self.narrative_label = Label(text="", color=(0.1, 0.1, 0.1, 1), halign="left", valign="top",
                                     size_hint_y=None)
        self.narrative_label.bind(texture_size=lambda inst, val: setattr(inst, "height", val[1]))
        self.narrative_label.bind(size=lambda inst, val: setattr(inst, "text_size", (val[0], None)))
        narrative_scroll.add_widget(self.narrative_label)
        left.add_widget(narrative_scroll)

        right = BoxLayout(orientation="vertical", spacing=8, size_hint_x=0.6)

        pdf_title = Label(text="Resume Preview", color=(1, 1, 1, 1), size_hint=(1, None), height=30, bold=True)
        style_container(pdf_title, PALETTE["orange"], width=1.5)
        right.add_widget(pdf_title)

        nav_bar = BoxLayout(orientation="horizontal", spacing=5, size_hint=(1, None), height=40)

        prev_btn = Button(text="◄ Previous", size_hint_x=0.25)
        style_button(prev_btn, PALETTE["blue"])
        prev_btn.bind(on_press=lambda _: self.prev_page())

        self.page_label = Label(text="No PDF loaded", color=(0.1, 0.1, 0.1, 1), size_hint_x=0.5)

        next_btn = Button(text="Next ►", size_hint_x=0.25)
        style_button(next_btn, PALETTE["blue"])
        next_btn.bind(on_press=lambda _: self.next_page())

        nav_bar.add_widget(prev_btn)
        nav_bar.add_widget(self.page_label)
        nav_bar.add_widget(next_btn)
        right.add_widget(nav_bar)

        pdf_container = BoxLayout(orientation="vertical", size_hint=(1, 1), padding=10)
        style_container(pdf_container, (0.95, 0.95, 0.95, 1), width=2)

        pdf_scroll = ScrollView(size_hint=(1, 1), do_scroll_x=False, do_scroll_y=True, bar_width=10)

        a4_container = BoxLayout(orientation="vertical", size_hint=(None, None), padding=0)
        a4_container.bind(minimum_height=lambda inst, val: setattr(inst, "height", val))

        self.pdf_image = Image(size_hint=(None, None), allow_stretch=True, keep_ratio=True)
        a4_container.add_widget(self.pdf_image)

        pdf_scroll.add_widget(a4_container)
        pdf_container.add_widget(pdf_scroll)
        right.add_widget(pdf_container)

        open_external_btn = Button(text="Open in External Viewer", size_hint=(1, None), height=35)
        style_button(open_external_btn, PALETTE["gray"])
        open_external_btn.bind(on_press=lambda _: self.open_resume_external())
        right.add_widget(open_external_btn)

        top.add_widget(left)
        top.add_widget(right)
        root.add_widget(top)

        status_bar = BoxLayout(orientation="horizontal", size_hint=(1, 0.12), spacing=10, padding=[20, 5])
        style_container(status_bar, (1, 1, 1, 1), width=1.5)

        to_interview = Button(text="TO INTERVIEW", bold=True)
        style_button(to_interview, PALETTE["yellow"], text_color=(0, 0, 0, 1))
        interviewed = Button(text="INTERVIEWED", bold=True)
        style_button(interviewed, PALETTE["orange"])
        hired = Button(text="HIRED", bold=True)
        style_button(hired, PALETTE["green"])
        rejected = Button(text="REJECTED", bold=True)
        style_button(rejected, PALETTE["red"])
        back_btn = Button(text="BACK", bold=True)
        style_button(back_btn, PALETTE["gray"])

        to_interview.bind(on_press=lambda _i: self.set_status("To Interview"))
        interviewed.bind(on_press=lambda _i: self.set_status("Interviewed"))
        hired.bind(on_press=lambda _i: self.set_status("Hired"))
        rejected.bind(on_press=lambda _i: self.set_status("Rejected"))
        back_btn.bind(on_press=self.go_back)

        status_bar.add_widget(to_interview)
        status_bar.add_widget(interviewed)
        status_bar.add_widget(hired)
        status_bar.add_widget(rejected)
        status_bar.add_widget(back_btn)
        root.add_widget(status_bar)

        self.add_widget(root)

    def load_pdf(self, pdf_path):
        self.pdf_pages = []
        self.current_page = 0

        if not pdf_path or not os.path.exists(pdf_path):
            self.page_label.text = "PDF not found"
            self.pdf_image.texture = None
            return

        try:
            doc = fitz.open(pdf_path)

            for page_num in range(len(doc)):
                page = doc.load_page(page_num)
                pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
                img_data = pix.tobytes("png")
                self.pdf_pages.append(img_data)

            doc.close()

            if self.pdf_pages:
                self.display_page(0)
            else:
                self.page_label.text = "No pages found"

        except Exception as e:
            self.page_label.text = f"Error loading PDF: {str(e)}"
            self.pdf_image.texture = None

    def display_page(self, page_num):
        if 0 <= page_num < len(self.pdf_pages):
            self.current_page = page_num

            data = BytesIO(self.pdf_pages[page_num])
            core_image = CoreImage(data, ext="png")
            self.pdf_image.texture = core_image.texture

            available_width = Window.width * 0.6 * 0.85
            a4_width = available_width
            a4_height = a4_width * 1.414

            self.pdf_image.size = (a4_width, a4_height)
            self.page_label.text = f"Page {page_num + 1} of {len(self.pdf_pages)}"
        else:
            self.page_label.text = "Invalid page"

    def prev_page(self):
        if self.current_page > 0:
            self.display_page(self.current_page - 1)

    def next_page(self):
        if self.current_page < len(self.pdf_pages) - 1:
            self.display_page(self.current_page + 1)

    def load_applicant(self, id_):
        self.current_id = id_
        if self.db is None:
            self.db = self.manager.get_screen("main").db
        rec = self.db.get_by_id(id_)
        if not rec:
            return

        fname, lname = rec[1] or "", rec[2] or ""
        dob_iso = rec[3] or None
        gender = rec[4] or ""
        email = rec[5] or ""
        phone = rec[6] or ""
        position = rec[7] or ""
        experience = rec[8] or 0
        education = rec[9] or ""
        self.resume_path = rec[10] or ""
        status = rec[11] or "Pending"
        application_date = rec[12] or today_str()
        status_date = rec[13] or today_str()

        self.name_header.text = f"Name: {fname} {lname}"

        age = calc_age_from_iso(dob_iso)
        age_text = f"{age}" if age is not None else "Age unavailable"
        dob_display = dob_iso if dob_iso else "unknown birth date"

        if gender.lower() == "male":
            pronoun_subject = "He"
            pronoun_possessive = "His"
        elif gender.lower() == "female":
            pronoun_subject = "She"
            pronoun_possessive = "Her"
        else:
            pronoun_subject = "They"
            pronoun_possessive = "Their"

        narrative = (
            f"Applicant {fname} {lname}, {age_text} years old, was born on {dob_display} and identifies as {gender}. "
            f"{pronoun_subject} applied for the position of {position} on {application_date}. "
            f"{pronoun_possessive} contact details are email {email} and phone {phone}. "
            f"Education background includes {education}, with {experience} years of working experience. "
            f"The application is marked as {status} on {status_date}."
        )
        self.narrative_label.text = narrative

        self.load_pdf(self.resume_path)

    def set_status(self, new_status):
        if not self.current_id:
            return
        rec = self.db.get_by_id(self.current_id)
        if not rec:
            return
        payload = {
            "fname": rec[1], "lname": rec[2], "dob": rec[3], "gender": rec[4],
            "email": rec[5], "phone": rec[6], "position": rec[7], "experience": rec[8],
            "education": rec[9], "resume_path": rec[10],
            "status": new_status, "application_date": rec[12] or today_str(),
            "status_date": today_str(), "deleted_at": rec[14]
        }
        self.db.update(self.current_id, payload)
        self.load_applicant(self.current_id)
        self.manager.get_screen("main").refresh_table()

    def open_resume_external(self):
        if self.resume_path and os.path.exists(self.resume_path):
            webbrowser.open(f"file://{os.path.abspath(self.resume_path)}")

    def go_back(self, _instance):
        self.manager.transition = SlideTransition(direction="right")
        self.manager.current = "main"


# ---------------- ApplicationApp ----------------
class ApplicationApp(App):
    def build(self):
        sm = ScreenManager()
        sm.add_widget(LoginScreen(name="login"))
        sm.add_widget(RegisterScreen(name="register"))
        sm.add_widget(MainScreen(name="main"))
        sm.add_widget(ProfileScreen(name="profile"))
        return sm

    def on_stop(self):
        try:
            main_screen = self.root.get_screen("main")
            if main_screen.db:
                main_screen.db.close()
        except Exception:
            pass


if __name__ == "__main__":
    ApplicationApp().run()