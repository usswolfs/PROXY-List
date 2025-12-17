from flask import Flask, request, redirect, url_for, render_template, session, send_from_directory, flash, abort, jsonify
import os
import time
import logging
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import shutil
import json
import psutil
import re

def sanitize_filename(filename):
    """Sanitizes a filename to prevent directory traversal and remove dangerous characters, but allows unicode."""
    # Remove dangerous characters but keep unicode letters, numbers, and some special characters
    filename = re.sub(r'[<>:"/\\|?*\n\r\t]', '', filename)
    # Prevent directory traversal
    filename = filename.replace('..', '')
    # Strip leading/trailing whitespace and dots
    filename = filename.strip('. ')
    if not filename:
        filename = "untitled"
    return filename

# -----------------------------
# تنظیمات پایه
# -----------------------------
app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET", "change-this-secret-in-production")
app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024 * 1024  # 10 GB

# دایرکتوری‌ها
LOG_DIR = os.environ.get("LOG_DIR", "logs")
QUOTA_FILE = os.path.join(LOG_DIR, "quotas.json")
SETTINGS_FILE = os.path.join(LOG_DIR, "settings.json")
USERS_FILE = os.path.join(LOG_DIR, "users.json")

os.makedirs(LOG_DIR, exist_ok=True)

# Load settings into app.config for consistency
def load_app_settings():
    default_settings = {
        "upload_path": "uploads",
        "user_path": "user_uploads",
        "public_limit_mb": None
    }
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, 'r') as f:
                loaded_settings = json.load(f)
                app.config.update(loaded_settings)
        except (IOError, json.JSONDecodeError):
            app.config.update(default_settings)
    else:
        app.config.update(default_settings)

    # Ensure directories exist
    os.makedirs(app.config['upload_path'], exist_ok=True)
    os.makedirs(app.config['user_path'], exist_ok=True)

load_app_settings()

app.config['USERS_FILE'] = USERS_FILE # Set this for user management functions


logging.basicConfig(filename=os.path.join(LOG_DIR, 'admin.log'), level=logging.INFO,
                    format='%(asctime)s - %(message)s')

# دیتابیس ساده کاربران (در حافظه)
users = {}

def save_users(file_path=None):
    """Saves the global users dictionary to a JSON file."""
    global users
    if file_path is None:
        file_path = app.config.get('USERS_FILE', USERS_FILE)
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with open(file_path, 'w', encoding='utf-8') as f:
        json.dump(users, f, indent=4, ensure_ascii=False)

def load_users(file_path=None):
    """Loads users from a JSON file into the global users dictionary."""
    global users
    if file_path is None:
        file_path = app.config.get('USERS_FILE', USERS_FILE)
    if os.path.exists(file_path):
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
                users = json.loads(content) if content else {}
        except (json.JSONDecodeError, IOError):
            users = {}
    else:
        users = {}

def initialize_app():
    """Load users and create admin if it doesn't exist."""
    load_users()
    if "admin" not in users:
        users["admin"] = generate_password_hash(os.environ.get('ADMIN_DEFAULT_PASSWORD', 'admin'))
        save_users()


# رمز اضافی برای مشاهده فایل‌های کاربران (برای محیط توسعه). در تولیدی بهتر است از 2FA استفاده شود.
ADMIN_VIEW_PASSWORD = os.environ.get('ADMIN_VIEW_PASSWORD', 'usswolf')

# بارگذاری کوتا
if os.path.exists(QUOTA_FILE):
    try:
        with open(QUOTA_FILE, 'r') as f:
            QUOTAS = json.load(f)
    except Exception:
        QUOTAS = {}
else:
    QUOTAS = {}


def save_quotas():
    with open(QUOTA_FILE, 'w') as f:
        json.dump(QUOTAS, f)


def save_settings():
    # Save relevant keys from app.config to the settings file
    settings_to_save = {
        'upload_path': app.config.get('upload_path'),
        'user_path': app.config.get('user_path'),
        'public_limit_mb': app.config.get('public_limit_mb')
    }
    with open(SETTINGS_FILE, 'w') as f:
        json.dump(settings_to_save, f)


# -----------------------------
# توابع کمکی
# -----------------------------

def log_admin_action(action: str):
    if session.get("is_admin"):
        username = session.get('username', 'unknown')
        logging.info(f"Admin {username} performed: {action}")


def get_available_drives():
    drives = []
    for partition in psutil.disk_partitions():
        try:
            usage = psutil.disk_usage(partition.mountpoint)
            drives.append({
                'device': partition.device,
                'mountpoint': partition.mountpoint,
                'fstype': partition.fstype,
                'total_gb': round(usage.total / (1024**3), 2),
                'used_gb': round(usage.used / (1024**3), 2),
                'free_gb': round(usage.free / (1024**3), 2),
                'percent': usage.percent
            })
        except Exception:
            pass
    return drives


def get_files_with_details(directory: str):
    files = []
    if not os.path.exists(directory):
        return files
    for filename in os.listdir(directory):
        path = os.path.join(directory, filename)
        if os.path.isfile(path):
            size = os.path.getsize(path) / (1024 * 1024)
            mtime = time.ctime(os.path.getmtime(path))
            files.append({"name": filename, "size_mb": round(size, 2), "mtime": mtime})
    files.sort(key=lambda x: x["name"].lower())
    return files


def get_user_items_recursive(directory: str):
    """
    Recursively gets all files in a directory and its subdirectories,
    returning a list of dictionaries with file details, including the relative path.
    """
    files_details = []
    if not os.path.exists(directory):
        return files_details

    for root, _, files in os.walk(directory):
        for filename in files:
            full_path = os.path.join(root, filename)
            relative_path = os.path.relpath(full_path, directory)
            try:
                size = os.path.getsize(full_path) / (1024 * 1024)
                mtime = time.ctime(os.path.getmtime(full_path))
                files_details.append({
                    "name": filename,
                    "path": relative_path,
                    "size_mb": round(size, 2),
                    "mtime": mtime
                })
            except OSError:
                # Ignore files that can't be accessed
                continue

    files_details.sort(key=lambda x: x["path"].lower())
    return files_details


def search_files(files, query):
    if not query:
        return files
    # Search in the 'path' field, which includes the full relative path
    return [f for f in files if query.lower() in f.get("path", f.get("name", "")).lower()]


def get_user_usage_mb(username: str) -> float:
    path = os.path.join(app.config.get("user_path"), username)
    if not os.path.exists(path):
        return 0.0
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            total += os.path.getsize(os.path.join(root, f))
    return round(total / (1024 * 1024), 2)


def get_disk_info_mb(path='/'):
    total, used, free = shutil.disk_usage(path)
    return {'total_mb': round(total / (1024 * 1024), 2), 'used_mb': round(used / (1024 * 1024), 2), 'free_mb': round(free / (1024 * 1024), 2)}


def get_user_folder_tree(username: str):
    """ساختار درختی پوشه‌ها برای کاربر"""
    base_path = os.path.join(app.config.get("user_path"), username)
    if not os.path.exists(base_path):
        return []

    def scan_directory(path, relative_path=""):
        items = []
        try:
            for item in os.listdir(path):
                item_path = os.path.join(path, item)
                if os.path.isdir(item_path):
                    rel_path = os.path.join(relative_path, item) if relative_path else item
                    items.append({
                        'name': item,
                        'path': rel_path,
                        'children': scan_directory(item_path, rel_path)
                    })
        except Exception:
            pass
        return items

    return scan_directory(base_path)


def get_user_files_tree(username: str):
    """ساختار درختی فایل‌ها و پوشه‌های کاربر"""
    base_path = os.path.join(app.config.get("user_path"), username)
    if not os.path.exists(base_path):
        return []

    def scan_directory(path, relative_path=""):
        items = []
        try:
            for item in os.listdir(path):
                item_path = os.path.join(path, item)
                rel_path = os.path.join(relative_path, item) if relative_path else item

                if os.path.isdir(item_path):
                    items.append({
                        'type': 'folder',
                        'name': item,
                        'path': rel_path,
                        'children': scan_directory(item_path, rel_path)
                    })
                else:
                    size = os.path.getsize(item_path) / (1024 * 1024)
                    mtime = os.path.getmtime(item_path)
                    ext = item.split('.')[-1].lower() if '.' in item else ''
                    items.append({
                        'type': 'file',
                        'name': item,
                        'path': rel_path,
                        'size_mb': round(size, 2),
                        'mtime': mtime,
                        'mtime_formatted': time.ctime(mtime),
                        'extension': ext,
                        'is_image': ext in ['jpg', 'jpeg', 'png', 'gif', 'webp'],
                        'is_video': ext in ['mp4', 'avi', 'mkv', 'mov', 'webm']
                    })
        except Exception:
            pass
        return items

    return scan_directory(base_path)


def get_icon_for_extension(ext: str) -> str:
    """Map file extension to Font Awesome icon class."""
    ext = ext.lower()
    if ext in ['jpg', 'jpeg', 'png', 'gif', 'webp', 'bmp', 'svg']:
        return 'fas fa-file-image text-success'
    if ext in ['mp4', 'avi', 'mkv', 'mov', 'webm']:
        return 'fas fa-file-video text-danger'
    if ext in ['mp3', 'wav', 'ogg', 'flac']:
        return 'fas fa-file-audio text-info'
    if ext in ['doc', 'docx', 'odt', 'rtf']:
        return 'fas fa-file-word text-primary'
    if ext in ['xls', 'xlsx', 'csv', 'ods']:
        return 'fas fa-file-excel text-success'
    if ext in ['ppt', 'pptx']:
        return 'fas fa-file-powerpoint text-warning'
    if ext in ['pdf']:
        return 'fas fa-file-pdf text-danger'
    if ext in ['zip', 'rar', '7z', 'tar', 'gz']:
        return 'fas fa-file-archive text-warning'
    if ext in ['txt', 'md', 'log']:
        return 'fas fa-file-alt text-secondary'
    if ext in ['html', 'css', 'js', 'json', 'xml', 'py', 'sh']:
        return 'fas fa-file-code text-info'
    return 'fas fa-file text-muted'


def truncate_filename(filename: str, max_length: int = 20):
    """کوتاه کردن نام فایل با ... در وسط"""
    if len(filename) <= max_length:
        return filename

    name_parts = filename.rsplit('.', 1)
    name = name_parts[0]
    ext = name_parts[1] if len(name_parts) > 1 else ''

    if len(name) <= max_length - len(ext) - 1:
        return filename

    # محاسبه طول برای ابتدا و انتها
    available = max_length - len(ext) - 4  # 4 برای "..." و "."
    start_len = available // 2
    end_len = available - start_len

    truncated = f"{name[:start_len]}...{name[-end_len:]}"
    return f"{truncated}.{ext}" if ext else truncated

# -----------------------------
# Routes
# -----------------------------

@app.route("/")
def index():
    return render_template('index.html')


@app.route("/public")
def public():
    upload_path = app.config.get("upload_path")
    all_files = get_files_with_details(upload_path)
    query = request.args.get("search", "")
    files = search_files(all_files, query)
    public_limit = app.config.get("public_limit_mb")
    current_size = sum(f["size_mb"] for f in all_files)

    return render_template('public.html', files=files, query=query, current_size=current_size, public_limit=public_limit)


@app.route("/upload_public", methods=["GET", "POST"])
def upload_public():
    files = request.files.getlist('files[]')
    if not files:
        return jsonify({'error': 'No files'}), 400

    public_limit = app.config.get('public_limit_mb')
    upload_path = app.config.get('upload_path')

    # محاسبه حجم جدید
    new_size_mb = 0.0
    for f in files:
        if f and f.filename:
            f.seek(0, os.SEEK_END)
            new_size_mb += f.tell() / (1024 * 1024)
            f.seek(0)

    if public_limit is not None:
        current_files = get_files_with_details(upload_path)
        current_size = sum(x['size_mb'] for x in current_files)
        if current_size + new_size_mb > float(public_limit):
            return jsonify({'error': f'محدودیت {public_limit} MB پر می‌شود'}), 400

    saved = []
    try:
        os.makedirs(upload_path, exist_ok=True)
        for f in files:
            if f and f.filename:
                filename = sanitize_filename(f.filename)
                dest = os.path.join(upload_path, filename)
                f.save(dest)
                saved.append(filename)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    return jsonify({'success': True, 'files': saved})


@app.route('/files/<path:filename>')
def serve_file(filename):
    upload_path = app.config.get('upload_path')
    safe_name = sanitize_filename(filename)
    return send_from_directory(upload_path, safe_name)


# Route برای ارسال فایل کاربر: فقط اگر خود کاربر یا ادمین با مجوز باشد
@app.route('/user_files/<username>/<path:filename>')
def user_files(username, filename):
    if 'username' not in session:
        abort(403)
    # فقط کاربر خودش یا ادمین مجاز
    if session.get('username') != username:
        if not (session.get('is_admin') and session.get('admin_view_auth')):
            abort(403)
    user_path = os.path.join(app.config.get('user_path'), username)
    safe_filename = filename # Already sanitized on upload, and we need to preserve paths
    return send_from_directory(user_path, safe_filename)


# -----------------------------
# Auth routes (register/login/logout/admin)
# -----------------------------
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        if username in users:
            flash('این نام کاربری قبلاً گرفته شده!', 'danger')
        elif len(password) < 6:
            flash('رمز عبور باید حداقل ۶ کاراکتر باشد!', 'danger')
        else:
            users[username] = generate_password_hash(password)
            save_users()
            os.makedirs(os.path.join(app.config.get('user_path'), username), exist_ok=True)
            flash('ثبت‌نام موفق! حالا وارد شوید.', 'success')
            return redirect('/login')

    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        if username in users and check_password_hash(users[username], password) and username != 'admin':
            session['username'] = username
            session['is_admin'] = False
            session['admin_view_auth'] = False
            flash('ورود موفقیت‌آمیز!', 'success')
            return redirect('/dashboard')
        flash('نام کاربری یا رمز اشتباه!', 'danger')

    return render_template('login.html')


@app.route('/admin_login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        if username == 'admin' and check_password_hash(users.get('admin'), password):
            session['username'] = username
            session['is_admin'] = True
            session['admin_view_auth'] = False
            flash('ورود ادمین موفقیت‌آمیز!', 'success')
            return redirect('/admin')
        flash('اطلاعات اشتباه!', 'danger')

    return render_template('admin_login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('خارج شدید.', 'info')
    return redirect('/')


@app.route('/change_password', methods=['GET', 'POST'])
def change_password():
    if 'username' not in session:
        abort(403)
    if request.method == 'POST':
        current = request.form['current_password']
        new = request.form['new_password']
        confirm = request.form['confirm_password']

        if not check_password_hash(users[session['username']], current):
            flash('رمز فعلی اشتباه است!', 'danger')
        elif len(new) < 6:
            flash('رمز جدید باید حداقل ۶ کاراکتر باشد!', 'danger')
        elif new != confirm:
            flash('رمز جدید و تکرار آن مطابقت ندارند!', 'danger')
        else:
            users[session['username']] = generate_password_hash(new)
            save_users()
            flash('رمز عبور با موفقیت تغییر کرد!', 'success')
            if session.get('is_admin'):
                log_admin_action('Changed password')
            return redirect('/admin' if session.get('is_admin') else '/dashboard')

    return render_template('change_password.html')


# -----------------------------
# داشبورد کاربر
# -----------------------------
@app.route('/dashboard')
def dashboard():
    """Redirects to the advanced file manager."""
    if 'username' not in session or session.get('is_admin'):
        abort(403)
    return redirect(url_for('file_manager'))


@app.route("/upload_user", methods=["GET", "POST"])
def upload_user():
    # Note: This function handles file uploads from the user's device to the server.
    # For security reasons, web applications cannot delete files from a user's local device.
    # The "move" functionality requested by the user is implemented as a server-side move,
    # allowing users to organize files that are already on the server.
    if 'username' not in session or session.get('is_admin'):
        return jsonify({'error': 'Unauthorized'}), 403

    files = request.files.getlist('files[]')
    if not files:
        return jsonify({'error': 'No files'}), 400

    username = session['username']
    current_usage = get_user_usage_mb(username)
    quota = QUOTAS.get(username, None)

    new_total_mb = 0
    for f in files:
        if f and f.filename:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(0)
            new_total_mb += size / (1024 * 1024)

    if quota is not None and (current_usage + new_total_mb) > float(quota):
        return jsonify({'error': f'سقف {quota} MB پر می‌شود'}), 400

    saved = []
    user_path = os.path.join(app.config.get('user_path'), username)
    os.makedirs(user_path, exist_ok=True)
    try:
        for f in files:
            if f and f.filename:
                filename = sanitize_filename(f.filename)
                dest = os.path.join(user_path, filename)
                f.save(dest)
                saved.append(filename)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    return jsonify({'success': True, 'files': saved})


@app.route('/delete_user_file/<path:filename>')
def delete_user_file(filename):
    if 'username' not in session or session.get('is_admin'):
        abort(403)
    safe_name = filename # Already sanitized
    path = os.path.join(app.config.get('user_path'), session['username'], safe_name)
    if os.path.exists(path):
        os.remove(path)
        flash(f'فایل {filename} حذف شد!', 'success')
    else:
        flash('فایل یافت نشد!', 'danger')
    return redirect('/dashboard')


# -----------------------------
# Admin panel and management
# -----------------------------
@app.route('/admin')
def admin_panel():
    if not session.get('is_admin'):
        abort(403)

    user_list = []
    for user in users.keys():
        if user == 'admin':
            continue
        path = os.path.join(app.config.get('user_path'), user)
        size = 0
        count = 0
        if os.path.exists(path):
            for root, _, files in os.walk(path):
                for f in files:
                    size += os.path.getsize(os.path.join(root, f))
            count = len(os.listdir(path))
        quota = QUOTAS.get(user, None)
        user_list.append({"name": user, "count": count, "size_mb": round(size / (1024 * 1024), 2), "quota": quota})
    user_list.sort(key=lambda x: x['name'].lower())

    public_files = get_files_with_details(app.config.get('upload_path'))
    disk = get_disk_info_mb()
    logs = "هیچ لاگی موجود نیست."
    logpath = os.path.join(LOG_DIR, 'admin.log')
    if os.path.exists(logpath):
        try:
            with open(logpath, 'r') as f:
                lines = f.readlines()
                logs = ''.join(lines[-40:]) if lines else logs
        except Exception:
            pass

    return render_template('admin.html', user_list=user_list, public_files=public_files, disk=disk, logs=logs)


@app.route('/admin/settings', methods=['GET', 'POST'])
def admin_settings():
    if not session.get('is_admin'):
        abort(403)
    drives = get_available_drives()
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'set_paths':
            upload_drive = request.form.get('upload_drive')
            user_drive = request.form.get('user_drive')
            upload_folder = request.form.get('upload_folder', 'uploads')
            user_folder = request.form.get('user_folder', 'user_uploads')
            new_upload_path = os.path.join(upload_drive, upload_folder)
            new_user_path = os.path.join(user_drive, user_folder)
            try:
                os.makedirs(new_upload_path, exist_ok=True)
                os.makedirs(new_user_path, exist_ok=True)
                app.config['upload_path'] = new_upload_path
                app.config['user_path'] = new_user_path
                save_settings()
                flash('مسیرها با موفقیت تغییر کردند!', 'success')
                log_admin_action(f'Changed paths: upload={new_upload_path}, user={new_user_path}')
            except Exception as e:
                flash(f'خطا: {str(e)}', 'danger')
        elif action == 'set_public_limit':
            limit = request.form.get('public_limit', '').strip()
            if limit == '':
                app.config['public_limit_mb'] = None
                flash('محدودیت عمومی حذف شد', 'success')
            else:
                try:
                    app.config['public_limit_mb'] = float(limit)
                    flash(f'محدودیت عمومی: {limit} MB', 'success')
                except Exception:
                    flash('مقدار نامعتبر', 'danger')
            save_settings()
            log_admin_action(f"Set public limit: {limit if limit else 'unlimited'}")
        return redirect('/admin/settings')

    return render_template('admin_settings.html', drives=drives)


@app.route('/admin/auth_view', methods=['GET', 'POST'])
def admin_auth_view():
    if not session.get('is_admin'):
        abort(403)
    redirect_to = request.args.get('next', '/admin')
    if request.method == 'POST':
        password = request.form.get('password', '')
        if password == ADMIN_VIEW_PASSWORD:
            session['admin_view_auth'] = True
            flash('دسترسی مجاز شد!', 'success')
            log_admin_action('Authorized view access')
            return redirect(redirect_to)
        flash('رمز اشتباه!', 'danger')

    return render_template('admin_auth_view.html')


@app.route('/admin/user/<username>')
def admin_view_user(username):
    if not session.get('is_admin'):
        abort(403)
    if not session.get('admin_view_auth'):
        return redirect(url_for('admin_auth_view', next=request.url))
    if username not in users or username == 'admin':
        flash('کاربر یافت نشد!', 'danger')
        return redirect('/admin')

    path = os.path.join(app.config.get('user_path'), username)
    all_files = get_user_items_recursive(path)
    query = request.args.get('search', '')
    files = search_files(all_files, query)
    log_admin_action(f'Viewed files of user {username}')
    usage = get_user_usage_mb(username)
    quota = QUOTAS.get(username, None)

    return render_template('admin_view_user.html', username=username, files=files, usage=usage, quota=quota)


@app.route('/admin/delete_user_file/<username>/<path:filename>', methods=['POST'])
def admin_delete_user_file(username, filename):
    if not session.get('is_admin'):
        abort(403)
    if not session.get('admin_view_auth'):
        return redirect(url_for('admin_auth_view', next=request.url))
    if username not in users or username == 'admin':
        flash('کاربر یافت نشد!', 'danger')
        return redirect('/admin')
    path = os.path.join(app.config.get('user_path'), username, filename) # Already sanitized
    if os.path.exists(path):
        os.remove(path)
        flash(f'فایل {filename} از کاربر {username} حذف شد!', 'success')
        log_admin_action(f'Deleted file {filename} from user {username}')
    else:
        flash('فایل یافت نشد!', 'danger')
    return redirect(f'/admin/user/{username}')


@app.route('/admin/delete_public/<path:filename>', methods=['POST'])
def admin_delete_public(filename):
    if not session.get('is_admin'):
        abort(403)
    if not session.get('admin_view_auth'):
        return redirect(url_for('admin_auth_view', next=request.url))
    path = os.path.join(app.config.get('upload_path'), sanitize_filename(filename))
    if os.path.exists(path):
        os.remove(path)
        flash(f'فایل عمومی {filename} حذف شد!', 'success')
        log_admin_action(f'Deleted public file {filename}')
    else:
        flash('فایل عمومی یافت نشد!', 'danger')
    return redirect('/admin')


@app.route('/admin/set_quota', methods=['POST'])
def admin_set_quota():
    if not session.get('is_admin'):
        abort(403)
    username = request.form.get('username')
    quota = request.form.get('quota', '').strip()
    if username not in users or username == 'admin':
        flash('کاربر یافت نشد.', 'danger')
        return redirect('/admin')
    if quota == '':
        if username in QUOTAS:
            QUOTAS.pop(username)
            save_quotas()
            flash('سقف حذف شد.', 'success')
        else:
            flash('سقفی برای این کاربر تنظیم نشده بود.', 'info')
        return redirect('/admin')
    try:
        q = float(quota)
        if q < 0:
            raise ValueError
    except Exception:
        flash('مقدار نامعتبر است.', 'danger')
        return redirect('/admin')
    QUOTAS[username] = q
    save_quotas()
    flash(f'سقف برای کاربر {username} تنظیم شد: {q} MB', 'success')
    log_admin_action(f'Set quota for {username}: {q} MB')
    return redirect('/admin')


@app.route('/admin/set_quota_individual/<username>', methods=['POST'])
def admin_set_quota_individual(username):
    if not session.get('is_admin') or not session.get('admin_view_auth'):
        abort(403)
    if username not in users or username == 'admin':
        flash('کاربر یافت نشد.', 'danger')
        return redirect('/admin')
    quota = request.form.get('quota', '').strip()
    if quota == '':
        if username in QUOTAS:
            QUOTAS.pop(username)
            save_quotas()
            flash('سقف حذف شد.', 'success')
        else:
            flash('سقفی برای این کاربر تنظیم نشده بود.', 'info')
        return redirect(f'/admin/user/{username}')
    try:
        q = float(quota)
        if q < 0:
            raise ValueError
    except Exception:
        flash('مقدار نامعتبر است.', 'danger')
        return redirect(f'/admin/user/{username}')
    QUOTAS[username] = q
    save_quotas()
    flash(f'سقف برای کاربر {username} تنظیم شد: {q} MB', 'success')
    log_admin_action(f'Set quota for {username}: {q} MB')
    return redirect(f'/admin/user/{username}')


# -----------------------------
# اجرای برنامه
# -----------------------------


# ==================== Routes فایل منیجر ====================

@app.route('/dashboard/file_manager')
def file_manager():
    """فایل منیجر پیشرفته"""
    if 'username' not in session or session.get('is_admin'):
        abort(403)

    username = session['username']
    usage = get_user_usage_mb(username)
    quota = QUOTAS.get(username)
    user_path = os.path.join(app.config.get('user_path'), username)
    current_folder = request.args.get('folder', '')
    query = request.args.get('search', '')

    full_path = os.path.join(user_path, current_folder) if current_folder else user_path

    if not os.path.exists(full_path) or not full_path.startswith(user_path):
        flash('پوشه یافت نشد!', 'danger')
        return redirect('/dashboard/file_manager')

    items = []
    if query:
        # Recursive search through all user files and folders
        for root, dirs, files in os.walk(user_path):
            # Add directories that match
            for d in dirs:
                item_path = os.path.join(root, d)
                relative_path = os.path.relpath(item_path, user_path)
                if query.lower() in relative_path.lower():
                    items.append({
                        'type': 'folder',
                        'name': d,
                        'path': relative_path,
                        'truncated_name': truncate_filename(d, 25)
                    })
            # Add files that match
            for f in files:
                item_path = os.path.join(root, f)
                relative_path = os.path.relpath(item_path, user_path)
                if query.lower() in relative_path.lower():
                    try:
                        size = os.path.getsize(item_path) / (1024 * 1024)
                        mtime = os.path.getmtime(item_path)
                        ext = f.split('.')[-1].lower() if '.' in f else ''
                        items.append({
                            'type': 'file',
                            'name': f,
                            'path': relative_path,
                            'size_mb': round(size, 2),
                            'mtime': time.ctime(mtime),
                            'mtime_timestamp': mtime,
                            'extension': ext,
                            'is_image': ext in ['jpg', 'jpeg', 'png', 'gif', 'webp'],
                            'is_video': ext in ['mp4', 'avi', 'mkv', 'mov', 'webm'],
                            'is_audio': ext in ['mp3', 'wav', 'ogg', 'flac'],
                            'truncated_name': truncate_filename(f, 25),
                            'icon': get_icon_for_extension(ext)
                        })
                    except OSError:
                        continue
    else:
        # List items in the current folder
        for item_name in os.listdir(full_path):
            item_path = os.path.join(full_path, item_name)
            relative_path = os.path.join(current_folder, item_name) if current_folder else item_name

            if os.path.isdir(item_path):
                items.append({
                    'type': 'folder',
                    'name': item_name,
                    'path': relative_path,
                    'truncated_name': truncate_filename(item_name, 25)
                })
            else:
                try:
                    size = os.path.getsize(item_path) / (1024 * 1024)
                    mtime = os.path.getmtime(item_path)
                    ext = item_name.split('.')[-1].lower() if '.' in item_name else ''
                    items.append({
                        'type': 'file',
                        'name': item_name,
                        'path': relative_path,
                        'size_mb': round(size, 2),
                        'mtime': time.ctime(mtime),
                        'mtime_timestamp': mtime,
                        'extension': ext,
                        'is_image': ext in ['jpg', 'jpeg', 'png', 'gif', 'webp'],
                        'is_video': ext in ['mp4', 'avi', 'mkv', 'mov', 'webm'],
                        'is_audio': ext in ['mp3', 'wav', 'ogg', 'flac'],
                        'truncated_name': truncate_filename(item_name, 25),
                        'icon': get_icon_for_extension(ext)
                    })
                except OSError:
                    continue

    items.sort(key=lambda x: (x['type'] != 'folder', x['name'].lower()))
    parent_folder = os.path.dirname(current_folder) if current_folder and not query else None

    return render_template('file_manager.html',
        items=items,
        current_folder=current_folder,
        parent_folder=parent_folder,
        username=username,
        query=query,
        usage=usage,
        quota=quota
    )


@app.route('/dashboard/create_folder', methods=['POST'])
def create_folder():
    """ایجاد پوشه جدید"""
    if 'username' not in session or session.get('is_admin'):
        return jsonify({'error': 'Unauthorized'}), 403

    username = session['username']
    folder_name = request.form.get('folder_name', '').strip()
    current_folder = request.form.get('current_folder', '')

    if not folder_name:
        return jsonify({'error': 'نام پوشه خالی است'}), 400

    folder_name = sanitize_filename(folder_name)
    user_path = os.path.join(app.config.get('user_path'), username)
    new_folder_path = os.path.join(user_path, current_folder, folder_name)

    if not new_folder_path.startswith(user_path):
        return jsonify({'error': 'مسیر نامعتبر'}), 403

    try:
        os.makedirs(new_folder_path, exist_ok=True)
        return jsonify({'success': True, 'message': 'پوشه ایجاد شد'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/dashboard/move_files', methods=['POST'])
def move_files():
    """انتقال فایل‌ها"""
    if 'username' not in session or session.get('is_admin'):
        return jsonify({'error': 'Unauthorized'}), 403

    username = session['username']
    files = request.form.getlist('files[]')
    destination = request.form.get('destination', '')

    user_path = os.path.join(app.config.get('user_path'), username)
    dest_path = os.path.join(user_path, destination) if destination else user_path

    if not dest_path.startswith(user_path):
        return jsonify({'error': 'مسیر نامعتبر'}), 403

    os.makedirs(dest_path, exist_ok=True)
    moved = []
    errors = []

    for file_path in files:
        src = os.path.join(user_path, file_path)
        if not src.startswith(user_path) or not os.path.exists(src):
            errors.append(f'{file_path}: فایل یافت نشد')
            continue

        filename = os.path.basename(file_path)
        dest = os.path.join(dest_path, filename)

        try:
            shutil.move(src, dest)
            moved.append(filename)
        except Exception as e:
            errors.append(f'{filename}: {str(e)}')

    return jsonify({'success': True, 'moved': moved, 'errors': errors})


@app.route('/dashboard/restore_files', methods=['POST'])
def restore_files():
    """بازگرداندن فایل‌ها به ریشه"""
    if 'username' not in session or session.get('is_admin'):
        return jsonify({'error': 'Unauthorized'}), 403

    username = session['username']
    files = request.form.getlist('files[]')
    user_path = os.path.join(app.config.get('user_path'), username)

    restored = []
    errors = []

    for file_path in files:
        src = os.path.join(user_path, file_path)
        if not src.startswith(user_path) or not os.path.exists(src):
            errors.append(f'{file_path}: فایل یافت نشد')
            continue

        filename = os.path.basename(file_path)
        dest = os.path.join(user_path, filename)

        if os.path.dirname(src) == user_path:
            errors.append(f'{filename}: قبلاً در ریشه است')
            continue

        try:
            shutil.move(src, dest)
            restored.append(filename)
        except Exception as e:
            errors.append(f'{filename}: {str(e)}')

    return jsonify({'success': True, 'restored': restored, 'errors': errors})


@app.route('/dashboard/delete_files', methods=['POST'])
def delete_files():
    """حذف فایل‌های انتخابی"""
    if 'username' not in session or session.get('is_admin'):
        return jsonify({'error': 'Unauthorized'}), 403

    username = session['username']
    files = request.form.getlist('files[]')
    user_path = os.path.join(app.config.get('user_path'), username)

    deleted = []
    errors = []

    for file_path in files:
        full_path = os.path.join(user_path, file_path)
        if not full_path.startswith(user_path) or not os.path.exists(full_path):
            errors.append(f'{file_path}: فایل یافت نشد')
            continue

        try:
            if os.path.isdir(full_path):
                shutil.rmtree(full_path)
            else:
                os.remove(full_path)
            deleted.append(file_path)
        except Exception as e:
            errors.append(f'{file_path}: {str(e)}')

    return jsonify({'success': True, 'deleted': deleted, 'errors': errors})


@app.route('/dashboard/filter_by_date', methods=['POST'])
def filter_by_date():
    """فیلتر فایل‌ها بر اساس تاریخ"""
    if 'username' not in session or session.get('is_admin'):
        return jsonify({'error': 'Unauthorized'}), 403

    username = session['username']
    start_date = request.form.get('start_date')
    end_date = request.form.get('end_date')
    file_types = request.form.getlist('file_types[]')
    destination = request.form.get('destination', '')
    action = request.form.get('action', 'move')

    try:
        import datetime
        start_timestamp = datetime.datetime.strptime(start_date, '%Y-%m-%d').timestamp()
        end_timestamp = datetime.datetime.strptime(end_date, '%Y-%m-%d').timestamp() + 86400
    except Exception:
        return jsonify({'error': 'تاریخ نامعتبر'}), 400

    user_path = os.path.join(app.config.get('user_path'), username)
    dest_path = os.path.join(user_path, destination) if destination else user_path

    if not dest_path.startswith(user_path):
        return jsonify({'error': 'مسیر نامعتبر'}), 403

    os.makedirs(dest_path, exist_ok=True)

    matched_files = []
    for root, dirs, files in os.walk(user_path):
        for file in files:
            file_path = os.path.join(root, file)
            mtime = os.path.getmtime(file_path)

            if not (start_timestamp <= mtime <= end_timestamp):
                continue

            ext = file.split('.')[-1].lower() if '.' in file else ''
            is_image = ext in ['jpg', 'jpeg', 'png', 'gif', 'webp']
            is_video = ext in ['mp4', 'avi', 'mkv', 'mov', 'webm']

            if file_types:
                if 'image' in file_types and not is_image:
                    continue
                if 'video' in file_types and not is_video:
                    continue
                if not is_image and not is_video:
                    continue

            matched_files.append(file_path)

    processed = []
    errors = []

    for src in matched_files:
        filename = os.path.basename(src)
        dest = os.path.join(dest_path, filename)

        try:
            if action == 'move':
                shutil.move(src, dest)
            else:
                shutil.copy2(src, dest)
            processed.append(filename)
        except Exception as e:
            errors.append(f'{filename}: {str(e)}')

    return jsonify({'success': True, 'processed': processed, 'count': len(processed), 'errors': errors})


@app.route('/dashboard/rename_item', methods=['POST'])
def rename_item():
    if 'username' not in session or session.get('is_admin'):
        return jsonify({'error': 'Unauthorized'}), 403

    username = session['username']
    original_path = request.form.get('path')
    new_name = request.form.get('new_name')

    if not original_path or not new_name:
        return jsonify({'error': 'Path and new name are required'}), 400

    user_path = os.path.join(app.config.get('user_path'), username)
    full_original_path = os.path.join(user_path, original_path)

    if not full_original_path.startswith(user_path) or not os.path.exists(full_original_path):
        return jsonify({'error': 'Invalid path'}), 403

    new_name = sanitize_filename(new_name)
    new_path = os.path.join(os.path.dirname(full_original_path), new_name)

    try:
        shutil.move(full_original_path, new_path)
        return jsonify({'success': True, 'message': 'Item renamed successfully'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/dashboard/copy_item', methods=['POST'])
def copy_item():
    if 'username' not in session or session.get('is_admin'):
        return jsonify({'error': 'Unauthorized'}), 403

    username = session['username']
    source_path = request.form.get('path')
    destination_folder = request.form.get('destination', '') # Relative to user's root

    if not source_path:
        return jsonify({'error': 'Source path is required'}), 400

    user_path = os.path.join(app.config.get('user_path'), username)
    full_source_path = os.path.join(user_path, source_path)
    full_dest_folder = os.path.join(user_path, destination_folder)

    if not full_source_path.startswith(user_path) or not os.path.exists(full_source_path) or not full_dest_folder.startswith(user_path):
        return jsonify({'error': 'Invalid path'}), 403

    os.makedirs(full_dest_folder, exist_ok=True)

    try:
        if os.path.isdir(full_source_path):
            shutil.copytree(full_source_path, os.path.join(full_dest_folder, os.path.basename(full_source_path)))
        else:
            shutil.copy2(full_source_path, full_dest_folder)
        return jsonify({'success': True, 'message': 'Item copied successfully'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/dashboard/get_folder_tree')
def get_folder_tree():
    """Get user's folder structure as JSON."""
    if 'username' not in session or session.get('is_admin'):
        return jsonify({'error': 'Unauthorized'}), 403

    username = session['username']
    tree = get_user_folder_tree(username)
    return jsonify(tree)


if __name__ == '__main__':
    initialize_app()
    print('=' * 60)
    print('سرور مدیریت فایل حرفه‌ای آماده است!')
    print('=' * 60)
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)
