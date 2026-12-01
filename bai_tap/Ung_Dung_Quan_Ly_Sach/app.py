import os
import uuid
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import FlaskForm
from flask_login import login_required, current_user, login_user, logout_user, UserMixin, login_manager, LoginManager
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy import String, Integer, Float, ForeignKey, func, or_, extract
from wtforms import StringField, TextAreaField, SubmitField, SelectField, IntegerField, FloatField
from wtforms.validators import DataRequired, Email, Optional, Regexp, NumberRange, ValidationError
from flask_wtf.csrf import CSRFProtect
from flask_wtf.file import FileField, FileAllowed
from werkzeug.utils import secure_filename
from werkzeug.datastructures import FileStorage

class Base(DeclarativeBase):
    pass

db = SQLAlchemy(model_class=Base)

app = Flask(__name__)
app.config["SECRET_KEY"] = "bi-mat-quan-ly-sach"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///qlsach.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# ==================================================================
# ==================== MODELS ====================
# ==================================================================

class Category(db.Model):
    __tablename__ = 'categories'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=True)

    books: Mapped[list["Book"]] = relationship(back_populates="category", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Category {self.name}>"

class Book(db.Model):
    __tablename__ = 'books'
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    author: Mapped[str] = mapped_column(String(100), nullable=False)
    publisher: Mapped[str] = mapped_column(String(150), nullable=True) # Nhà xuất bản
    description: Mapped[str] = mapped_column(String(1000), nullable=True) # Mô tả
    price: Mapped[float] = mapped_column(Float, default=0.0)
    year: Mapped[int] = mapped_column(Integer, nullable=True)
    stock: Mapped[int] = mapped_column(Integer, default=10) # Tồn kho
    image: Mapped[str] = mapped_column(String(200), nullable=True) # Đường dẫn ảnh
    category_id: Mapped[int] = mapped_column(ForeignKey('categories.id'), nullable=False)
    category: Mapped["Category"] = relationship(back_populates="books")
    order_details: Mapped[list["OrderDetail"]] = relationship(back_populates="book")

class Order(db.Model):
    __tablename__ = 'orders'
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    email: Mapped[str] = mapped_column(String(120), nullable=True)
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    note: Mapped[str] = mapped_column(String(500), nullable=True)
    total_amount: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(50), default='Chờ xác nhận')
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)

    histories = db.relationship('OrderHistory', backref='order', lazy=True, cascade="all, delete")
    details: Mapped[list["OrderDetail"]] = relationship(back_populates="order", cascade="all, delete-orphan")

class OrderHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('orders.id'), nullable=False)
    status = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)

class OrderDetail(db.Model):
    __tablename__ = 'order_details'
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('orders.id'), nullable=False)
    book_id: Mapped[int] = mapped_column(ForeignKey('books.id'), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)

    order: Mapped["Order"] = relationship(back_populates="details")
    book: Mapped["Book"] = relationship(back_populates="order_details")

class CheckoutForm(FlaskForm):
    name = StringField('Họ tên', validators=[DataRequired(message="Bắt buộc nhập họ tên")])
    phone = StringField('Số điện thoại', validators=[
        DataRequired(message="Bắt buộc nhập số điện thoại"),
        Regexp(r'^0\d{9}$', message="Số điện thoại gồm 10 chữ số, bắt đầu bằng 0")
    ])
    email = StringField('Email', validators=[Optional(), Email(message="Email không đúng định dạng")])
    address = TextAreaField('Địa chỉ giao hàng', validators=[DataRequired(message="Bắt buộc nhập địa chỉ")])
    note = TextAreaField('Ghi chú')
    submit = SubmitField('Xác nhận đặt hàng')

class BookForm(FlaskForm):
    title = StringField('Tên sách', validators=[DataRequired(message="Vui lòng nhập tên sách")])
    author = StringField('Tác giả', validators=[DataRequired(message="Vui lòng nhập tác giả")])
    category_id = SelectField('Danh mục', coerce=int)
    year = IntegerField('Năm xuất bản', validators=[NumberRange(min=1900, max=datetime.now().year, message="Năm xuất bản không hợp lệ")])
    price = FloatField('Giá (đồng)', validators=[NumberRange(min=1000, message="Giá phải từ 1.000đ trở lên")])
    stock = IntegerField('Tồn kho', validators=[NumberRange(min=0, message="Tồn kho không được âm")])
    description = TextAreaField('Mô tả')
    image = FileField('Ảnh bìa', validators=[
        FileAllowed(['jpg', 'png', 'webp'], 'Chỉ cho phép ảnh JPG, PNG, WEBP')
    ])
    submit = SubmitField('Lưu')

    # Custom validator kiểm tra trùng tên sách
    def validate_title(self, title):
        # Lấy id sách đang sửa (nếu có) từ request
        book_id = request.view_args.get('id') 
        existing_book = Book.query.filter(func.lower(Book.title) == func.lower(title.data)).first()
        if existing_book:
            # Nếu đang thêm mới HOẶC đang sửa nhưng trùng tên với sách KHÁC
            if not book_id or int(book_id) != existing_book.id:
                raise ValidationError('Tên sách đã tồn tại. Vui lòng chọn tên khác.')

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(100), nullable=False)
    
    # Cách 1: Dùng Boolean (True = Admin, False = User)
    is_admin = db.Column(db.Boolean, default=False)

with app.app_context():
    db.create_all()
    if not User.query.filter_by(username='admin').first():
        db.session.add_all([
            User(username='admin', password='123', is_admin=True),
            User(username='user', password='123', is_admin=False)
        ])
        db.session.commit()
    if Category.query.count() == 0:
        c1 = Category(name="Công nghệ thông tin", description="Sách lập trình, mạng, CSDL")
        c2 = Category(name="Văn học", description="Tiểu thuyết, truyện ngắn")
        c3 = Category(name="Kinh tế", description="Quản trị, tài chính, khởi nghiệp")
        db.session.add_all([c1, c2, c3])
        db.session.commit()

        db.session.add_all([
            Book(title="Lập trình Python từ cơ bản đến nâng cao", author="Nguyễn Văn A", price=150000, year=2024, stock=12, image="python.jpg", category_id=c1.id),
            Book(title="Thiết kế Web với Flask & Bootstrap", author="Trần Thị B", price=120000, year=2023, stock=8, image="flask_bootstrap.jpg", category_id=c1.id),
            Book(title="Dế Mèn Phiêu Lưu Ký", author="Tô Hoài", price=65000, year=2021, stock=15, image="de_men.jpg", category_id=c2.id),
            Book(title="Dạy Con Làm Giàu", author="Robert Kiyosaki", price=180000, year=2022, stock=4, image="lam_giau.jpg", category_id=c3.id)
        ])
        db.session.commit()

@app.get('/seed')
def seed():
    if db.session.scalar(db.select(func.count(Category.id))) > 0:
        return "Đã có dữ liệu mẫu!"

    c1 = Category(name="Công nghệ thông tin", description="Sách lập trình, mạng, CSDL")
    c2 = Category(name="Văn học", description="Tiểu thuyết, truyện ngắn")
    c3 = Category(name="Kinh tế", description="Quản trị, tài chính, khởi nghiệp")
    db.session.add_all([c1, c2, c3])
    db.session.commit()

    b1 = Book(title="Lập trình Python từ cơ bản đến nâng cao", author="Nguyễn Văn A", price=150000, year=2024, image="python.jpg", category_id=c1.id)
    b2 = Book(title="Thiết kế Web với Flask & Bootstrap", author="Trần Thị B", price=120000, year=2023, image="flask_bootstrap.jpg", category_id=c1.id)
    b3 = Book(title="Dế Mèn Phiêu Lưu Ký", author="Tô Hoài", price=65000, year=2021, image="de_men.jpg", category_id=c2.id)
    b4 = Book(title="Dạy Con Làm Giàu", author="Robert Kiyosaki", price=180000, year=2022, image="lam_giau.jpg", category_id=c3.id)
    db.session.add_all([b1, b2, b3, b4])
    db.session.commit()

    return redirect(url_for('admin_dashboard'))

@app.route('/create-users')
def create_users():
    # Kiểm tra nếu chưa có tài khoản admin thì tạo mới
    if not User.query.filter_by(username='admin').first():
        admin = User(username='admin', password='123', is_admin=True)
        user = User(username='user', password='123', is_admin=False)
        db.session.add_all([admin, user])
        db.session.commit()
        return "Đã tạo xong! Admin: admin / 123 | Khách hàng: user / 123"
    return "Tài khoản mẫu đã tồn tại! (Admin: admin / 123 | Khách: user / 123)"

# Helper active navbar link
@app.context_processor
def inject_helpers():
    def is_active(path):
        return "active" if request.path == path else ""
    return {
        "is_active": is_active,
        "current_year": datetime.now().year,
        "site_name": "Nhà sách Sông Hương"
    }

@app.context_processor
def inject_cart_data():
    cart = session.get('cart', {})
    # Tính tổng quantity của tất cả các sách trong giỏ
    cart_total_qty = sum(item['quantity'] for item in cart.values())
    return dict(cart_total_qty=cart_total_qty)

from functools import wraps

@app.context_processor
def inject_admin_badges():
    pending_count = db.session.query(func.count(Order.id)).filter(Order.status == 'Chờ xác nhận').scalar() or 0
    return dict(pending_orders_count=pending_count)

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            flash('Bạn không có quyền truy cập trang quản trị!', 'danger')
            return redirect(url_for('store'))
        return f(*args, **kwargs)
    return decorated_function

# ==================================================================
# ===================================== ADMIN ====================
# ==================================================================

@app.route('/admin')
@login_required
@admin_required
def admin_dashboard():
    # 1. Số đầu sách
    total_books = db.session.query(func.count(Book.id)).scalar()
    
    # 2. Số đơn Chờ xác nhận
    pending_orders = db.session.query(func.count(Order.id)).filter(Order.status == 'Chờ xác nhận').scalar()
    
    # 3. Doanh thu tháng này (Giả sử bảng Order của bạn chưa có cột ngày tạo, mình tính tạm tổng tất cả đơn Hoàn tất. Nếu có cột created_at thì thêm filter tháng)
    revenue = db.session.query(func.sum(OrderDetail.quantity * OrderDetail.price)).join(Order, Order.id == OrderDetail.order_id).filter(Order.status == 'Hoàn tất').scalar() or 0
    
    # 4. Số sách sắp hết (Tồn kho <= 5)
    low_stock_count = db.session.query(func.count(Book.id)).filter(Book.stock <= 5).scalar()
    
    # 5 đơn mới nhất
    recent_orders = Order.query.order_by(Order.id.desc()).limit(5).all()
    
    # Danh sách sách sắp hết
    low_stock_books = Book.query.filter(Book.stock <= 5).all()
    
    return render_template('admin/dashboard.html', 
                           total_books=total_books, pending_orders=pending_orders, 
                           revenue=revenue, low_stock_count=low_stock_count,
                           recent_orders=recent_orders, low_stock_books=low_stock_books)

@app.route('/admin/books')
def admin_books():
    page = request.args.get('page', 1, type=int)
    keyword = request.args.get('keyword', '')
    cat_id = request.args.get('category', type=int)
    stock_filter = request.args.get('stock_filter', '')

    query = Book.query

    # Tìm theo tên hoặc tác giả
    if keyword:
        search = f"%{keyword}%"
        query = query.filter(db.or_(Book.title.ilike(search), Book.author.ilike(search)))
    
    # Lọc theo danh mục
    if cat_id:
        query = query.filter(Book.category_id == cat_id)
        
    # Lọc theo tồn kho
    if stock_filter == 'in_stock':
        query = query.filter(Book.stock > 5)
    elif stock_filter == 'low_stock':
        query = query.filter(Book.stock > 0, Book.stock <= 5)
    elif stock_filter == 'out_of_stock':
        query = query.filter(Book.stock == 0)

    # Sắp xếp mới nhất trước và phân trang (5 cuốn/trang)
    pagination = query.order_by(Book.id.desc()).paginate(page=page, per_page=5, error_out=False)
    
    categories = Category.query.all()
    return render_template('admin/books.html', pagination=pagination, categories=categories)

@app.route('/admin/books/<int:id>/delete', methods=['POST'])
def delete_book(id):
    book = Book.query.get_or_404(id)
    
    # Kiểm tra xem sách đã có trong đơn hàng nào chưa
    is_in_order = OrderDetail.query.filter_by(book_id=book.id).first()
    if is_in_order:
        flash('Không thể xoá sách này vì đã phát sinh đơn hàng!', 'danger')
    else:
        db.session.delete(book)
        db.session.commit()
        # Tuỳ chọn: Xoá luôn file ảnh cũ trong thư mục static/img nếu cần
        flash('Đã xoá sách thành công!', 'success')
        
    return redirect(url_for('admin_books'))

@app.route('/admin/books/new', methods=['GET', 'POST'])
@app.route('/admin/books/<int:id>/edit', methods=['GET', 'POST'])
def edit_book(id=None):
    book = Book.query.get(id) if id else Book()
    old_image = book.image 
    form = BookForm(obj=book)
    
    # Đổ dữ liệu Category vào SelectField
    form.category_id.choices = [(c.id, c.name) for c in Category.query.all()]
    
    if form.validate_on_submit():
        form.populate_obj(book)
        
        # Xử lý upload ảnh
        file = form.image.data
        if isinstance(file, FileStorage) and file.filename:
            # Lấy đuôi file (vd: .jpg)
            ext = os.path.splitext(file.filename)[1]
            # Tạo tên file ngẫu nhiên để tránh trùng
            new_filename = uuid.uuid4().hex + ext
            # Đường dẫn lưu file (bạn nhớ tạo thư mục static/img nhé)
            save_path = os.path.join(app.root_path, 'static', 'img', new_filename)
            file.save(save_path)
            
            # Xoá ảnh cũ nếu có và nếu đang sửa sách
            if old_image and id:
                old_path = os.path.join(app.root_path, 'static', 'img', old_image)
                if os.path.exists(old_path) and old_image != 'default.jpg':
                    os.remove(old_path)
                    
            book.image = new_filename
        else:
            # Nếu không upload ảnh mới, giữ nguyên ảnh cũ
            if id:
                book.image = old_image
            else:
                book.image = None  # Hoặc để trống nếu muốn
            
        if not id:
            db.session.add(book) # Thêm mới
            flash('Thêm sách thành công!', 'success')
        else:
            flash('Cập nhật sách thành công!', 'success') # Sửa
            
        db.session.commit()
        return redirect(url_for('admin_books'))
        
    return render_template('admin/book_form.html', form=form, book=book)

#1. CRUD DANH MỤC
# @app.route('/categories')
# def list_categories():
#     categories = db.session.scalars(db.select(Category)).all()
#     return render_template('categories.html', categories=categories)

# @app.route('/categories/add', methods=['POST'])
# def add_category():
#     name = request.form.get('name', '').strip()
#     description = request.form.get('description', '').strip()

#     if not name:
#         flash('Tên danh mục không được để trống!', 'danger')
#         return redirect(url_for('list_categories'))

#     existing = db.session.scalar(db.select(Category).filter_by(name=name))
#     if existing:
#         flash('Tên danh mục này đã tồn tại!', 'warning')
#         return redirect(url_for('list_categories'))

#     new_cat = Category(name=name, description=description)
#     db.session.add(new_cat)
#     db.session.commit()
#     flash('Thêm danh mục thành công!', 'success')
#     return redirect(url_for('list_categories'))

# @app.route('/categories/edit/<int:id>', methods=['POST'])
# def edit_category(id):
#     cat = db.session.get(Category, id)
#     if not cat:
#         flash('Không tìm thấy danh mục!', 'danger')
#         return redirect(url_for('list_categories'))

#     name = request.form.get('name', '').strip()
#     description = request.form.get('description', '').strip()

#     if not name:
#         flash('Tên danh mục không được để trống!', 'danger')
#         return redirect(url_for('list_categories'))

#     cat.name = name
#     cat.description = description
#     db.session.commit()
#     flash('Cập nhật danh mục thành công!', 'success')
#     return redirect(url_for('list_categories'))

# @app.route('/categories/delete/<int:id>', methods=['POST'])
# def delete_category(id):
    cat = db.session.get(Category, id)
    if cat:
        db.session.delete(cat)
        db.session.commit()
        flash('Xóa danh mục thành công!', 'info')
    return redirect(url_for('list_categories'))

# 2. CRUD SÁCH THEO DANH MỤC
# @app.route('/books')
# def list_books():
#     category_id = request.args.get('category_id', type=int)
#     categories = db.session.scalars(db.select(Category)).all()

#     stmt = db.select(Book)
#     selected_category = None

#     if category_id:
#         stmt = stmt.where(Book.category_id == category_id)
#         selected_category = db.session.get(Category, category_id)

#     books = db.session.scalars(stmt).all()
#     return render_template('books.html', books=books, categories=categories, selected_category=selected_category)

# @app.route('/books/add', methods=['POST'])
# def add_book():
#     title = request.form.get('title', '').strip()
#     author = request.form.get('author', '').strip()
#     price = request.form.get('price', type=float, default=0.0)
#     year = request.form.get('year', type=int)
#     category_id = request.form.get('category_id', type=int)

#     if not title or not author or not category_id:
#         flash('Tên sách, tác giả và danh mục là bắt buộc!', 'danger')
#         return redirect(url_for('list_books'))

#     new_book = Book(title=title, author=author, price=price, year=year, category_id=category_id)
#     db.session.add(new_book)
#     db.session.commit()
#     flash('Thêm sách mới thành công!', 'success')
#     return redirect(url_for('list_books', category_id=category_id))

# @app.route('/books/edit/<int:id>', methods=['POST'])
# def edit_book(id):
#     book = db.session.get(Book, id)
#     if not book:
#         flash('Không tìm thấy sách!', 'danger')
#         return redirect(url_for('list_books'))

#     book.title = request.form.get('title', '').strip()
#     book.author = request.form.get('author', '').strip()
#     book.price = request.form.get('price', type=float, default=0.0)
#     book.year = request.form.get('year', type=int)
#     book.category_id = request.form.get('category_id', type=int)

#     db.session.commit()
#     flash('Cập nhật thông tin sách thành công!', 'success')
#     return redirect(url_for('list_books', category_id=book.category_id))

# @app.route('/books/delete/<int:id>', methods=['POST'])
# def delete_book(id):
    book = db.session.get(Book, id)
    if book:
        cat_id = book.category_id
        db.session.delete(book)
        db.session.commit()
        flash('Đã xóa sách!', 'info')
        return redirect(url_for('list_books', category_id=cat_id))
    return redirect(url_for('list_books'))

@app.route('/admin/categories', methods=['GET', 'POST'])
def admin_categories():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        
        if not name:
            flash('Tên danh mục không được để trống.', 'danger')
        else:
            # Kiểm tra trùng tên (không phân biệt hoa thường)
            existing = Category.query.filter(func.lower(Category.name) == func.lower(name)).first()
            if existing:
                flash('Danh mục đã tồn tại.', 'danger')
            else:
                new_cat = Category(name=name, description=description)
                db.session.add(new_cat)
                db.session.commit()
                flash('Thêm danh mục thành công!', 'success')
        return redirect(url_for('admin_categories'))

    # Dùng group_by để đếm số sách
    categories_with_count = db.session.query(
        Category, func.count(Book.id)
    ).outerjoin(Book, Category.id == Book.category_id).group_by(Category.id).all()
    
    return render_template('admin/categories.html', categories=categories_with_count)

@app.route('/admin/categories/<int:id>/delete', methods=['POST'])
def delete_category(id):
    cat = Category.query.get_or_404(id)
    book_count = Book.query.filter_by(category_id=id).count()
    
    if book_count > 0:
        flash(f"Không thể xoá '{cat.name}': còn {book_count} sách.", 'danger')
    else:
        db.session.delete(cat)
        db.session.commit()
        flash('Đã xoá danh mục.', 'success')
    return redirect(url_for('admin_categories'))

@app.route('/admin/categories/<int:id>/update', methods=['POST'])
def update_category(id):
    category = Category.query.get_or_404(id)
    name = request.form.get('name', '').strip()
    description = request.form.get('description', '').strip()

    if not name:
        flash('Tên danh mục không được để trống!', 'danger')
    else:
        exiting = Category.query.filter(func.lower(Category.name) == func.lower(name), Category.id != id).first()
        if exiting:
            flash('Tên danh mục đã tồn tại!', 'danger')
        else:
            category.name = name
            category.description = description
            db.session.commit()
            flash('Cập nhật danh mục thành công!', 'success')
        # flash('Tên danh mục không được để trống!', 'danger')

    return redirect(url_for('admin_categories'))

@app.route('/admin/orders')
def admin_orders():
    status_filter = request.args.get('status', '')
    keyword = request.args.get('keyword', '').strip()
    page = request.args.get('page', 1, type=int)

    # 1. Lấy số lượng đơn theo từng trạng thái (1 truy vấn group_by)
    status_counts_query = db.session.query(Order.status, func.count(Order.id)).group_by(Order.status).all()
    status_counts = {status: count for status, count in status_counts_query}
    total_all_orders = sum(status_counts.values())

    # 2. Xây dựng truy vấn danh sách đơn hàng
    query = Order.query
    
    if status_filter:
        query = query.filter(Order.status == status_filter)
    
    if keyword:
        # Tìm theo mã đơn (nếu keyword là số), tên khách, hoặc SĐT
        filters = [Order.customer_name.ilike(f'%{keyword}%'), Order.phone.ilike(f'%{keyword}%')]
        if keyword.isdigit():
            filters.append(Order.id == int(keyword))
        query = query.filter(or_(*filters))

    # Tính tổng giá trị của bộ lọc hiện tại (dòng cuối)
    # Lấy ra ID của các order trong query hiện tại để tính tổng
    filtered_orders = query.all()
    total_value = 0
    for o in filtered_orders:
        for item in o.details:  # Giả sử relationship tên là order_details
            total_value += item.quantity * item.price

    # Phân trang (mới nhất trước, 10 đơn/trang)
    pagination = query.order_by(Order.created_at.desc()).paginate(page=page, per_page=10)

    return render_template('admin/orders.html', 
                           pagination=pagination, 
                           status_counts=status_counts, 
                           total_all_orders=total_all_orders,
                           total_value=total_value,
                           current_status=status_filter,
                           keyword=keyword,
                           total_filtered=len(filtered_orders))

@app.route('/admin/orders/<int:id>', methods=['GET', 'POST'])
def order_detail(id):
    order = Order.query.get_or_404(id)
    
    if request.method == 'POST':
        new_status = request.form.get('status')
        action = request.form.get('action') # Nút "Cập nhật" hay "Huỷ đơn"
        
        if action == 'cancel':
            new_status = 'Đã huỷ'

        valid_transitions = {
            'Chờ xác nhận': ['Đang giao', 'Hoàn tất', 'Đã huỷ'],
            'Đang giao': ['Hoàn tất', 'Đã huỷ']
        }

        # Kiểm tra tính hợp lệ của việc chuyển trạng thái
        if order.status in ['Hoàn tất', 'Đã huỷ']:
            flash('Đơn hàng đã chốt, không thể thay đổi trạng thái nữa.', 'danger')
        elif new_status not in valid_transitions.get(order.status, []):
            flash('Chuyển trạng thái không hợp lệ!', 'danger')
        else:
            # Nếu huỷ đơn -> Hoàn lại tồn kho
            if new_status == 'Đã huỷ':
                for item in order.details:
                    item.book.stock += item.quantity
            
            # Cập nhật trạng thái và lưu lịch sử
            order.status = new_status
            history = OrderHistory(order_id=order.id, status=new_status)
            db.session.add(history)
            db.session.commit()
            
            flash('Cập nhật trạng thái đơn hàng thành công!', 'success')
            
        return redirect(url_for('order_detail', id=order.id)) # Chuẩn PRG
        
    return render_template('admin/order_detail.html', order=order)

# ==================================================================
# =============================== USer =============================
# ==================================================================

csrf = CSRFProtect(app)

@app.route('/store')
def store():
    # Lấy từ khóa tìm kiếm và danh mục từ URL
    search = request.args.get('search', '').strip()
    cat_id = request.args.get('category_id', type=int)
    
    stmt = db.select(Book)
    
    # Lọc theo tên sách HOẶC tác giả
    if search:
        stmt = stmt.where(or_(Book.title.ilike(f'%{search}%'), Book.author.ilike(f'%{search}%')))
    # Lọc theo danh mục
    if cat_id:
        stmt = stmt.where(Book.category_id == cat_id)
        
    books = db.session.scalars(stmt).all()
    categories = db.session.scalars(db.select(Category)).all()
    
    return render_template('store.html', books=books, categories=categories, search=search, cat_id=cat_id)

@app.route('/books/<int:id>')
def book_detail(id):
    book = db.session.get(Book, id)
    if not book:
        return "Sách không tồn tại", 404
        
    # Tính toán số lượng có thể thêm dựa trên tồn kho và số sách đã có trong giỏ
    cart = session.get('cart', {})
    in_cart_qty = cart.get(str(id), {}).get('quantity', 0)
    max_addable = book.stock - in_cart_qty
    
    return render_template('book_detail.html', book=book, in_cart_qty=in_cart_qty, max_addable=max_addable)

@app.route('/cart/add/<int:book_id>', methods=['POST'])
def add_to_cart(book_id):
    book = db.session.get(Book, book_id)
    if not book:
        return "Sách không tồn tại", 404
    
    qty_to_add = int(request.form.get('quantity', 1))
    
    if 'cart' not in session:
        session['cart'] = {}
        
    cart = session['cart']
    book_id_str = str(book_id)
    
    # Kiểm tra tồn kho ở server
    current_qty = cart.get(book_id_str, {}).get('quantity', 0)
    max_addable = book.stock - current_qty
    
    if qty_to_add < 1 or qty_to_add > max_addable:
        flash(f'Lỗi: Số lượng không hợp lệ. Bạn chỉ có thể thêm tối đa {max_addable} cuốn.', 'danger')
    else:
        if book_id_str in cart:
            cart[book_id_str]['quantity'] += qty_to_add
        else:
            cart[book_id_str] = {
                'title': book.title,
                'price': book.price,
                'quantity': qty_to_add
            }
        session.modified = True
        flash(f'Đã thêm {qty_to_add} x {book.title} vào giỏ hàng.', 'success')
    
    # Quay lại đúng trang đang xem (Store hoặc Book detail)
    next_url = request.form.get('next') or request.referrer or url_for('store')
    return redirect(next_url)

@app.route('/cart')
def cart():
    cart_session = session.get('cart', {})
    if not cart_session:
        return render_template('cart.html', cart_items=[], total=0)
    
    cart_items = []
    total = 0
    
    # Lấy giá mới nhất từ CSDL
    for book_id, item in cart_session.items():
        book = Book.query.get(book_id)
        if book:
            thanh_tien = book.price * item['quantity']
            total += thanh_tien
            cart_items.append({
                'book': book,
                'quantity': item['quantity'],
                'thanh_tien': thanh_tien
            })
            
    return render_template('cart.html', cart_items=cart_items, total=total)

@app.route('/update_cart', methods=['POST'])
def update_cart():
    book_id = request.form.get('book_id')
    action = request.form.get('action') # 'increase', 'decrease', 'remove', 'clear'
    
    cart = session.get('cart', {})
    
    if action == 'clear':
        session.pop('cart', None)
        flash('Đã xóa toàn bộ giỏ hàng.', 'success')
        return redirect(url_for('cart'))
        
    if book_id in cart:
        book = Book.query.get(book_id)
        if action == 'increase':
            if cart[book_id]['quantity'] < book.stock:
                cart[book_id]['quantity'] += 1
            else:
                flash('Số lượng vượt quá tồn kho!', 'danger')
        elif action == 'decrease':
            cart[book_id]['quantity'] -= 1
            if cart[book_id]['quantity'] <= 0:
                cart.pop(book_id)
        elif action == 'remove':
            cart.pop(book_id)
            
    session['cart'] = cart
    session.modified = True
    return redirect(url_for('cart'))

@app.route('/checkout', methods=['GET', 'POST'])
def checkout():
    cart_session = session.get('cart', {})
    # Giỏ rỗng mà vào checkout thì đuổi về cart
    if not cart_session:
        flash('Giỏ hàng trống, không thể thanh toán!', 'warning')
        return redirect(url_for('cart'))
        
    form = CheckoutForm()
    
    # Tính toán lại tổng tiền từ DB cho chắc chắn
    tamtinh = 0
    cart_items = []
    for book_id, item in cart_session.items():
        book = Book.query.get(book_id)
        if book:
            tamtinh += book.price * item['quantity']
            cart_items.append({'book': book, 'quantity': item['quantity']})
            
    # Phí ship: 20k, miễn phí nếu tạm tính >= 200k
    phi_giao_hang = 0 if tamtinh >= 200000 else 20000
    tong_thanh_toan = tamtinh + phi_giao_hang

    if form.validate_on_submit():
        # Kiểm tra lại tồn kho trước khi tạo đơn
        for item in cart_items:
            if item['quantity'] > item['book'].stock:
                flash(f"Sách '{item['book'].title}' không đủ hàng (chỉ còn {item['book'].stock}). Vui lòng điều chỉnh lại!", "danger")
                return redirect(url_for('cart'))
                
        try:
            # 1. Tạo đơn hàng (Chờ xác nhận)
            new_order = Order(
                customer_name=form.name.data,
                phone=form.phone.data,
                email=form.email.data,
                address=form.address.data,
                note=form.note.data,
                total_amount=tong_thanh_toan,
                status='Chờ xác nhận'
            )
            db.session.add(new_order)
            db.session.flush() # Để lấy new_order.id

            db.session.add(OrderHistory(order_id=new_order.id, status='Chờ xác nhận'))
            
            # 2. Tạo OrderItem và Trừ tồn kho
            for item in cart_items:
                book = item['book']
                order_item = OrderDetail(
                    order_id=new_order.id,
                    book_id=book.id,
                    quantity=item['quantity'],
                    price=book.price # Lưu đơn giá ngay lúc đặt
                )
                db.session.add(order_item)
                book.stock -= item['quantity'] # Trừ tồn kho
                
            db.session.commit()
            
            # 3. Xóa giỏ hàng
            session.pop('cart', None)
            flash('Đặt hàng thành công!', 'success')
            
            # 4. Chuyển hướng sang màn hình xem đơn hàng (ví dụ id 5)
            return redirect(url_for('order_success', order_id=new_order.id))
            
        except Exception as e:
            db.session.rollback()
            flash('Có lỗi xảy ra khi tạo đơn hàng.', 'danger')
            print(e)
            
    return render_template('checkout.html', form=form, cart_items=cart_items, tamtinh=tamtinh, phi_giao_hang=phi_giao_hang, tong_thanh_toan=tong_thanh_toan)

@app.route('/order-success/<int:order_id>')
def order_success(order_id):
    order = Order.query.get_or_404(order_id)
    return render_template('order_success.html', order=order)

# ================================== LOGIN / LOGOUT =========================

@app.route('/')
@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        if getattr(current_user, 'is_admin', False):
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('store'))

    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()

        if user and user.password == password:
            login_user(user)
            if getattr(user, 'is_admin', False):
                return redirect(url_for('admin_dashboard'))
            else:
                return redirect(url_for('store'))
        else:
            flash('Sai tên đăng nhập hoặc mật khẩu. Vui lòng thử lại!', 'danger')

    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Đã đăng xuất!', 'info')
    return redirect(url_for('login'))

if __name__ == '__main__':
    app.run(debug=True, port=5000)