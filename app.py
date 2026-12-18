import os
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import requests

app = Flask(__name__)

# --- КОНФІГУРАЦІЯ ---
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
app.config.update(
    SECRET_KEY=os.environ.get('SECRET_KEY', 'top-secret-key-2026'),
    SQLALCHEMY_DATABASE_URI='sqlite:///' + os.path.join(BASE_DIR, 'shop.db'),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    UPLOAD_FOLDER=os.path.join(BASE_DIR, 'static', 'uploads')
)

# --- ТЕЛЕГРАМ ДАНІ ---
TOKEN = os.environ.get('TG_TOKEN', "7968876999:AAH9C7A9Fj7Z1jdRAIRPmYG4d2VmVUicu7g")
CHAT_ID = os.environ.get('TG_CHAT_ID', "5382011410")
ADMIN_EMAIL = os.environ.get('ADMIN_EMAIL', 'r.litvinov0421@gmail.com').lower()

db = SQLAlchemy(app)
lm = LoginManager(app)
lm.login_view = 'login'

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)


# --- МОДЕЛІ БАЗИ ДАНИХ ---
class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(100), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    pwd = db.Column(db.String(200), nullable=False)
    is_adm = db.Column(db.Boolean, default=False)


class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    price = db.Column(db.Integer, nullable=False)
    code = db.Column(db.String(50))
    img = db.Column(db.String(200))
    fold = db.Column(db.String(100))
    desc = db.Column(db.Text)


class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_name = db.Column(db.String(100))
    phone = db.Column(db.String(30))
    address = db.Column(db.Text)
    product_title = db.Column(db.Text)
    total_price = db.Column(db.Integer, default=0)
    date = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(50), default='Нове')


class Review(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.Text)
    author = db.Column(db.String(100))
    date = db.Column(db.DateTime, default=datetime.utcnow)


@lm.user_loader
def load_user(u_id):
    if not u_id or not str(u_id).isdigit():
        return None
    return db.session.get(User, int(u_id))


# --- ФУНКЦІЯ ТЕЛЕГРАМ ---
def send_telegram_notification(name, phone, address, product_name, total=None):
    total_line = f"\n💰 Сума: {total} грн" if total is not None else ""
    message = (
        f"🖥 НОВЕ ЗАМОВЛЕННЯ!\n\n"
        f"👤 Клієнт: {name}\n"
        f"📞 Телефон: {phone}\n"
        f"📍 Адреса: {address}\n"
        f"📦 Товари: {product_name}{total_line}"
    )
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    try:
        r = requests.post(url, data={"chat_id": CHAT_ID, "text": message}, timeout=10)
        print(f"--- ВІДПОВІДЬ ТГ: {r.text} ---")
    except Exception as e:
        print(f"Помилка відправки в ТГ: {e}")


def get_cart_items():
    ids = session.get('cart', [])
    if not isinstance(ids, list) or not ids:
        return []
    valid_ids = [int(x) for x in ids if isinstance(x, int) or (isinstance(x, str) and x.isdigit())]
    if not valid_ids:
        return []
    products = Product.query.filter(Product.id.in_(valid_ids)).all()
    by_id = {p.id: p for p in products}
    return [by_id[pid] for pid in valid_ids if pid in by_id]


# --- ГОЛОВНІ СТОРІНКИ ---

@app.route('/')
def index():
    search = request.args.get('search', '').strip()
    sort = request.args.get('sort', 'new')
    query = Product.query
    if search:
        query = query.filter(Product.title.contains(search))
    if sort == 'low':
        query = query.order_by(Product.price.asc())
    elif sort == 'high':
        query = query.order_by(Product.price.desc())
    else:
        query = query.order_by(Product.id.desc())
    return render_template('index.html', items=query.all())


@app.route('/product/<int:id>')
def product(id):
    p = db.session.get(Product, id)
    if not p:
        return "Товар не знайдено", 404
    images = []
    if p.fold:
        p_path = os.path.join(app.config['UPLOAD_FOLDER'], p.fold)
        if os.path.isdir(p_path):
            images = sorted(os.listdir(p_path))
    return render_template('product.html', p=p, images=images)


@app.route('/reviews', methods=['GET', 'POST'])
def reviews():
    if request.method == 'POST':
        if not current_user.is_authenticated:
            flash("Увійдіть в акаунт, щоб залишити відгук.")
            return redirect(url_for('login'))
        text = request.form.get('text', '').strip()
        if not text:
            flash("Напишіть текст відгуку.")
            return redirect(url_for('reviews'))
        new_rev = Review(text=text, author=current_user.name)
        db.session.add(new_rev)
        db.session.commit()
        return redirect(url_for('reviews'))
    revs = Review.query.order_by(Review.date.desc()).all()
    return render_template('reviews.html', revs=revs)


# --- КОШИК ТА ЗАМОВЛЕННЯ ---

@app.route('/add_to_cart/<int:id>')
def add_to_cart(id):
    p = db.session.get(Product, id)
    if not p:
        return "Товар не знайдено", 404
    cart = session.get('cart', [])
    if not isinstance(cart, list):
        cart = []
    cart.append(p.id)
    session['cart'] = cart
    session.modified = True
    return redirect(url_for('cart'))


@app.route('/cart')
def cart():
    items = get_cart_items()
    total = sum(i.price or 0 for i in items)
    return render_template('cart.html', items=items, total=total)


@app.route('/checkout/<int:id>', methods=['GET', 'POST'])
def checkout_item(id):
    p = db.session.get(Product, id)
    if not p:
        return "Товар не знайдено", 404
    cart = session.get('cart', [])
    if not isinstance(cart, list):
        cart = []
    cart.append(p.id)
    session['cart'] = cart
    session.modified = True
    return redirect(url_for('cart'))


@app.route('/checkout', methods=['GET', 'POST'])
def checkout():
    if request.method == 'GET':
        return redirect(url_for('cart'))

    items = get_cart_items()
    if not items:
        flash("Кошик порожній.")
        return redirect(url_for('index'))

    phone = request.form.get('phone', '').strip()
    city = request.form.get('city', '').strip()
    address_raw = request.form.get('address', '').strip()
    address = f"{city}, {address_raw}" if city and address_raw else (address_raw or city)

    if not phone or not address:
        flash("Вкажіть телефон та адресу/спосіб отримання.")
        return redirect(url_for('cart'))

    titles = ", ".join(i.title for i in items)
    total = sum(i.price or 0 for i in items)
    u_name = current_user.name if current_user.is_authenticated else "Гість"

    new_order = Order(
        user_name=u_name,
        phone=phone,
        address=address,
        product_title=titles,
        total_price=total
    )
    db.session.add(new_order)
    db.session.commit()

    send_telegram_notification(u_name, phone, address, titles, total=total)

    session.pop('cart', None)
    return render_template('thanks.html')


@app.route('/clear_cart')
def clear_cart():
    session.pop('cart', None)
    return redirect(url_for('index'))


# --- АДМІНКА ---

@app.route('/admin', methods=['GET', 'POST'])
@login_required
def admin():
    if not current_user.is_adm:
        return "403 No Access", 403

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        price_raw = request.form.get('price', '').strip()
        if not title or not price_raw.isdigit():
            flash("Вкажіть назву та коректну ціну товару.")
            return redirect(url_for('admin'))

        fold = secure_filename(title.replace(' ', '_')) or 'item'
        path = os.path.join(app.config['UPLOAD_FOLDER'], fold)
        os.makedirs(path, exist_ok=True)

        files = request.files.getlist('imgs')
        main_img = ""
        for i, f in enumerate(files):
            if f and f.filename:
                safe_name = secure_filename(f.filename)
                if not safe_name:
                    continue
                fname = f"{int(datetime.utcnow().timestamp())}_{i}_{safe_name}"
                f.save(os.path.join(path, fname))
                if not main_img:
                    main_img = fold + '/' + fname

        new_p = Product(
            title=title,
            price=int(price_raw),
            code=request.form.get('code', '').strip(),
            desc=request.form.get('desc', '').strip(),
            img=main_img,
            fold=fold
        )
        db.session.add(new_p)
        db.session.commit()
        return redirect(url_for('admin'))

    orders = Order.query.order_by(Order.date.desc()).all()
    items = Product.query.order_by(Product.id.desc()).all()
    return render_template('admin.html', orders=orders, items=items)


@app.route('/edit_product/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_product(id):
    if not current_user.is_adm:
        return "403 No Access", 403

    p = db.session.get(Product, id)
    if not p:
        return "Товар не знайдено", 404

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        price_raw = request.form.get('price', '').strip()
        if title:
            p.title = title
        if price_raw.isdigit():
            p.price = int(price_raw)
        p.code = request.form.get('code', '').strip()
        p.desc = request.form.get('desc', '').strip()
        db.session.commit()
        return redirect(url_for('admin'))

    return render_template('edit_product.html', product=p)


@app.route('/delete_product/<int:id>')
@login_required
def delete_product(id):
    if not current_user.is_adm:
        return "403 No Access", 403

    p = db.session.get(Product, id)
    if not p:
        return "Товар не знайдено", 404

    db.session.delete(p)
    db.session.commit()
    return redirect(url_for('admin'))


@app.route('/delete_order/<int:id>')
@login_required
def delete_order(id):
    if not current_user.is_adm:
        return "403 No Access", 403

    order = db.session.get(Order, id)
    if not order:
        return "Замовлення не знайдено", 404

    db.session.delete(order)
    db.session.commit()
    return redirect(url_for('admin'))


# --- ЛОГІН ТА РЕЄСТРАЦІЯ ---

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        pwd = request.form.get('pwd', '')
        u = User.query.filter_by(email=email).first()
        if u and check_password_hash(u.pwd, pwd):
            login_user(u)
            return redirect(url_for('index'))
        flash("Невірний email або пароль.")
    return render_template('login.html')



@app.route('/reg', methods=['GET', 'POST'])
def reg():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        name = request.form.get('name', '').strip()
        pwd = request.form.get('pwd', '')

        if not email or not name or not pwd:
            flash("Заповніть усі поля.")
            return render_template('register.html')

        if User.query.filter_by(email=email).first():
            flash("Користувач з таким email вже існує.")
            return render_template('register.html')

        u = User(
            email=email,
            name=name,
            pwd=generate_password_hash(pwd),
            is_adm=(email == ADMIN_EMAIL)
        )
        db.session.add(u)
        db.session.commit()
        login_user(u)
        return redirect(url_for('index'))

    return render_template('register.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(host='0.0.0.0', port=5000)