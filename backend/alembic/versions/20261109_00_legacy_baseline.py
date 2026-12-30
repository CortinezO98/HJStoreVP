# Esquema inicial historico HJStoreVP. DDL congelado del commit 4b54464feaaeb7aa5a61b96620690abaf5bbe88b.
# No depende de los modelos actuales. No modifica un esquema desconocido.
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql
import json

revision = "20261109_00"
down_revision = None
branch_labels = None
depends_on = None

_EXPECTED = {'addresses': {'columns': [['address_line1', 'VARCHAR(300)', False, None, False],
                           ['address_line2', 'VARCHAR(300)', True, None, False],
                           ['city', 'VARCHAR(100)', False, None, False],
                           ['created_at', 'DATETIME', False, None, False],
                           ['department', 'VARCHAR(100)', False, None, False],
                           ['full_name', 'VARCHAR(200)', False, None, False],
                           ['id', 'INTEGER', False, None, True],
                           ['is_default', 'TINYINT', False, None, False],
                           ['label', 'VARCHAR(100)', False, None, False],
                           ['phone', 'VARCHAR(50)', False, None, False],
                           ['postal_code', 'VARCHAR(20)', True, None, False],
                           ['updated_at', 'DATETIME', False, None, False],
                           ['user_id', 'INTEGER', False, None, False]],
               'fks': [[['user_id'], 'users', ['id'], 'CASCADE', '']],
               'indexes': [[['user_id'], False]],
               'pk': ['id'],
               'uniques': []},
 'categories': {'columns': [['active', 'TINYINT', False, None, False],
                            ['created_at', 'DATETIME', False, None, False],
                            ['description', 'TEXT', True, None, False],
                            ['id', 'INTEGER', False, None, True],
                            ['image_url', 'VARCHAR(500)', True, None, False],
                            ['name', 'VARCHAR(200)', False, None, False],
                            ['parent_id', 'INTEGER', True, None, False],
                            ['slug', 'VARCHAR(220)', False, None, False],
                            ['sort_order', 'INTEGER', False, None, False],
                            ['updated_at', 'DATETIME', False, None, False]],
                'fks': [[['parent_id'], 'categories', ['id'], 'SET NULL', '']],
                'indexes': [[['parent_id'], False], [['slug'], True]],
                'pk': ['id'],
                'uniques': [['slug']]},
 'inventory': {'columns': [['created_at', 'DATETIME', False, None, False],
                           ['id', 'INTEGER', False, None, True],
                           ['location_id', 'INTEGER', False, None, False],
                           ['product_id', 'INTEGER', False, None, False],
                           ['qty_available', 'INTEGER', False, None, False],
                           ['qty_reserved', 'INTEGER', False, None, False],
                           ['updated_at', 'DATETIME', False, None, False]],
               'fks': [[['location_id'], 'locations', ['id'], 'CASCADE', ''],
                       [['product_id'], 'products', ['id'], 'CASCADE', '']],
               'indexes': [[['location_id'], False],
                           [['product_id', 'location_id'], True],
                           [['product_id'], False]],
               'pk': ['id'],
               'uniques': [['product_id', 'location_id']]},
 'locations': {'columns': [['active', 'TINYINT', False, None, False],
                           ['address', 'TEXT', True, None, False],
                           ['created_at', 'DATETIME', False, None, False],
                           ['id', 'INTEGER', False, None, True],
                           ['name', 'VARCHAR(200)', False, None, False],
                           ['phone', 'VARCHAR(50)', True, None, False],
                           ['type', 'ENUM', False, None, False],
                           ['updated_at', 'DATETIME', False, None, False]],
               'fks': [],
               'indexes': [],
               'pk': ['id'],
               'uniques': []},
 'order_items': {'columns': [['cost_price', 'DECIMAL(12, 2)', False, None, False],
                             ['id', 'INTEGER', False, None, True],
                             ['margin_pct', 'DECIMAL(5, 2)', False, None, False],
                             ['order_id', 'INTEGER', False, None, False],
                             ['product_id', 'INTEGER', False, None, False],
                             ['product_name', 'VARCHAR(300)', False, None, False],
                             ['product_sku', 'VARCHAR(100)', False, None, False],
                             ['qty', 'INTEGER', False, None, False],
                             ['unit_price', 'DECIMAL(12, 2)', False, None, False]],
                 'fks': [[['order_id'], 'orders', ['id'], 'CASCADE', ''],
                         [['product_id'], 'products', ['id'], '', '']],
                 'indexes': [[['order_id'], False], [['product_id'], False]],
                 'pk': ['id'],
                 'uniques': []},
 'order_stock_reservations': {'columns': [['created_at', 'DATETIME', False, None, False],
                                          ['expires_at', 'DATETIME', False, None, False],
                                          ['id', 'INTEGER', False, None, True],
                                          ['location_id', 'INTEGER', False, None, False],
                                          ['order_id', 'INTEGER', False, None, False],
                                          ['order_item_id', 'INTEGER', False, None, False],
                                          ['product_id', 'INTEGER', False, None, False],
                                          ['qty', 'INTEGER', False, None, False],
                                          ['resolved_at', 'DATETIME', True, None, False],
                                          ['status', 'VARCHAR(20)', False, None, False]],
                              'fks': [[['location_id'], 'locations', ['id'], '', ''],
                                      [['order_id'], 'orders', ['id'], 'CASCADE', ''],
                                      [['order_item_id'], 'order_items', ['id'], 'CASCADE', ''],
                                      [['product_id'], 'products', ['id'], '', '']],
                              'indexes': [[['location_id'], False],
                                          [['order_id'], False],
                                          [['order_item_id'], True],
                                          [['product_id'], False],
                                          [['status', 'expires_at'], False]],
                              'pk': ['id'],
                              'uniques': [['order_item_id']]},
 'orders': {'columns': [['channel', 'ENUM', False, None, False],
                        ['created_at', 'DATETIME', False, None, False],
                        ['customer_id', 'INTEGER', True, None, False],
                        ['discount_amount', 'DECIMAL(14, 2)', False, None, False],
                        ['id', 'INTEGER', False, None, True],
                        ['location_id', 'INTEGER', True, None, False],
                        ['notes', 'TEXT', True, None, False],
                        ['order_number', 'VARCHAR(50)', False, None, False],
                        ['paid_at', 'DATETIME', True, None, False],
                        ['payment_method', 'VARCHAR(100)', True, None, False],
                        ['payment_ref', 'VARCHAR(300)', True, None, False],
                        ['shipping_address', 'LONGTEXT', True, None, False],
                        ['shipping_amount', 'DECIMAL(14, 2)', False, None, False],
                        ['status', 'ENUM', False, None, False],
                        ['subtotal', 'DECIMAL(14, 2)', False, None, False],
                        ['total_amount', 'DECIMAL(14, 2)', False, None, False],
                        ['total_cost', 'DECIMAL(14, 2)', False, None, False],
                        ['updated_at', 'DATETIME', False, None, False]],
            'fks': [[['customer_id'], 'users', ['id'], 'SET NULL', ''],
                    [['location_id'], 'locations', ['id'], 'SET NULL', '']],
            'indexes': [[['customer_id'], False],
                        [['location_id'], False],
                        [['order_number'], True],
                        [['status'], False]],
            'pk': ['id'],
            'uniques': [['order_number']]},
 'product_images': {'columns': [['alt_text', 'VARCHAR(300)', True, None, False],
                                ['id', 'INTEGER', False, None, True],
                                ['is_primary', 'TINYINT', False, None, False],
                                ['product_id', 'INTEGER', False, None, False],
                                ['sort_order', 'INTEGER', False, None, False],
                                ['url', 'VARCHAR(500)', False, None, False]],
                    'fks': [[['product_id'], 'products', ['id'], 'CASCADE', '']],
                    'indexes': [[['product_id'], False]],
                    'pk': ['id'],
                    'uniques': []},
 'products': {'columns': [['active', 'TINYINT', False, None, False],
                          ['attributes', 'LONGTEXT', True, None, False],
                          ['category_id', 'INTEGER', True, None, False],
                          ['cost_price', 'DECIMAL(12, 2)', False, None, False],
                          ['created_at', 'DATETIME', False, None, False],
                          ['description', 'TEXT', True, None, False],
                          ['featured', 'TINYINT', False, None, False],
                          ['id', 'INTEGER', False, None, True],
                          ['margin_pct', 'DECIMAL(5, 2)', False, None, False],
                          ['name', 'VARCHAR(300)', False, None, False],
                          ['sale_price', 'DECIMAL(12, 2)', False, None, False],
                          ['sku', 'VARCHAR(100)', False, None, False],
                          ['slug', 'VARCHAR(320)', False, None, False],
                          ['stock_min_alert', 'INTEGER', False, None, False],
                          ['updated_at', 'DATETIME', False, None, False]],
              'fks': [[['category_id'], 'categories', ['id'], 'SET NULL', '']],
              'indexes': [[['active'], False],
                          [['category_id'], False],
                          [['sku'], True],
                          [['slug'], True]],
              'pk': ['id'],
              'uniques': [['sku'], ['slug']]},
 'stock_movements': {'columns': [['created_at', 'DATETIME', False, None, False],
                                 ['created_by', 'INTEGER', True, None, False],
                                 ['id', 'INTEGER', False, None, True],
                                 ['location_id', 'INTEGER', False, None, False],
                                 ['movement_type', 'ENUM', False, None, False],
                                 ['notes', 'TEXT', True, None, False],
                                 ['product_id', 'INTEGER', False, None, False],
                                 ['qty', 'INTEGER', False, None, False],
                                 ['qty_after', 'INTEGER', False, None, False],
                                 ['qty_before', 'INTEGER', False, None, False],
                                 ['reference_id', 'INTEGER', True, None, False]],
                     'fks': [[['created_by'], 'users', ['id'], '', ''],
                             [['location_id'], 'locations', ['id'], '', ''],
                             [['product_id'], 'products', ['id'], '', '']],
                     'indexes': [[['created_by'], False],
                                 [['location_id'], False],
                                 [['product_id'], False]],
                     'pk': ['id'],
                     'uniques': []},
 'users': {'columns': [['active', 'TINYINT', False, None, False],
                       ['created_at', 'DATETIME', False, None, False],
                       ['email', 'VARCHAR(255)', False, None, False],
                       ['full_name', 'VARCHAR(200)', False, None, False],
                       ['hashed_password', 'VARCHAR(255)', False, None, False],
                       ['id', 'INTEGER', False, None, True],
                       ['location_id', 'INTEGER', True, None, False],
                       ['phone', 'VARCHAR(50)', True, None, False],
                       ['role', 'ENUM', False, None, False],
                       ['updated_at', 'DATETIME', False, None, False]],
           'fks': [[['location_id'], 'locations', ['id'], 'SET NULL', '']],
           'indexes': [[['email'], True], [['location_id'], False]],
           'pk': ['id'],
           'uniques': [['email']]}}

def _schema_signature(bind):
    inspector = sa.inspect(bind)
    if inspector.get_view_names():
        raise RuntimeError("Esquema con vistas no esperado; detener sin modificar")
    out = {}
    for name in sorted(set(inspector.get_table_names()) - {"alembic_version"}):
        columns = sorted([
            [str(c["name"]), str(c["type"]).upper(), bool(c["nullable"]),
             None if c.get("default") is None else str(c["default"]),
             c.get("autoincrement") is True]
            for c in inspector.get_columns(name)
        ], key=lambda x: x[0])
        fks = []
        for f in inspector.get_foreign_keys(name):
            opts = f.get("options") or {}
            fks.append([list(f["constrained_columns"]), f["referred_table"],
                        list(f["referred_columns"]),
                        str(opts.get("ondelete") or "").upper(), str(opts.get("onupdate") or "").upper()])
        indexes = [[list(i["column_names"]), bool(i.get("unique"))]
                   for i in inspector.get_indexes(name)]
        uniques = [list(u["column_names"]) for u in inspector.get_unique_constraints(name)]
        out[name] = {
            "columns": columns,
            "pk": list(inspector.get_pk_constraint(name).get("constrained_columns") or []),
            "fks": sorted(fks, key=repr),
            "indexes": sorted(indexes, key=repr),
            "uniques": sorted(uniques, key=repr),
        }
    return out


def _create():
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table('categories',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('slug', sa.String(length=220), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('image_url', sa.String(length=500), nullable=True),
    sa.Column('parent_id', sa.Integer(), nullable=True),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('sort_order', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['parent_id'], ['categories.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_categories_slug'), 'categories', ['slug'], unique=True)
    op.create_table('locations',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('type', sa.Enum('WEB', 'PHYSICAL', name='locationtype'), nullable=False),
    sa.Column('address', sa.Text(), nullable=True),
    sa.Column('phone', sa.String(length=50), nullable=True),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('products',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('name', sa.String(length=300), nullable=False),
    sa.Column('slug', sa.String(length=320), nullable=False),
    sa.Column('sku', sa.String(length=100), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('category_id', sa.Integer(), nullable=True),
    sa.Column('cost_price', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('margin_pct', sa.Numeric(precision=5, scale=2), nullable=False),
    sa.Column('sale_price', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('stock_min_alert', sa.Integer(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('featured', sa.Boolean(), nullable=False),
    sa.Column('attributes', sa.JSON(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['category_id'], ['categories.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_products_active'), 'products', ['active'], unique=False)
    op.create_index(op.f('ix_products_category_id'), 'products', ['category_id'], unique=False)
    op.create_index(op.f('ix_products_sku'), 'products', ['sku'], unique=True)
    op.create_index(op.f('ix_products_slug'), 'products', ['slug'], unique=True)
    op.create_table('users',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('email', sa.String(length=255), nullable=False),
    sa.Column('full_name', sa.String(length=200), nullable=False),
    sa.Column('hashed_password', sa.String(length=255), nullable=False),
    sa.Column('role', sa.Enum('SUPER_ADMIN', 'ADMIN', 'SELLER', 'CUSTOMER', name='userrole'), nullable=False),
    sa.Column('phone', sa.String(length=50), nullable=True),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('location_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_users_email'), 'users', ['email'], unique=True)
    op.create_table('addresses',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('label', sa.String(length=100), nullable=False),
    sa.Column('full_name', sa.String(length=200), nullable=False),
    sa.Column('phone', sa.String(length=50), nullable=False),
    sa.Column('address_line1', sa.String(length=300), nullable=False),
    sa.Column('address_line2', sa.String(length=300), nullable=True),
    sa.Column('city', sa.String(length=100), nullable=False),
    sa.Column('department', sa.String(length=100), nullable=False),
    sa.Column('postal_code', sa.String(length=20), nullable=True),
    sa.Column('is_default', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('inventory',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('product_id', sa.Integer(), nullable=False),
    sa.Column('location_id', sa.Integer(), nullable=False),
    sa.Column('qty_available', sa.Integer(), nullable=False),
    sa.Column('qty_reserved', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['product_id'], ['products.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('product_id', 'location_id', name='uq_product_location')
    )
    op.create_index('ix_inventory_product', 'inventory', ['product_id'], unique=False)
    op.create_table('orders',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('order_number', sa.String(length=50), nullable=False),
    sa.Column('customer_id', sa.Integer(), nullable=True),
    sa.Column('channel', sa.Enum('WEB', 'PHYSICAL', name='orderchannel'), nullable=False),
    sa.Column('location_id', sa.Integer(), nullable=True),
    sa.Column('status', sa.Enum('PENDING', 'PAID', 'PREPARING', 'SHIPPED', 'DELIVERED', 'CANCELLED', 'REFUNDED', name='orderstatus'), nullable=False),
    sa.Column('subtotal', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('discount_amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('shipping_amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('total_amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('total_cost', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('payment_method', sa.String(length=100), nullable=True),
    sa.Column('payment_ref', sa.String(length=300), nullable=True),
    sa.Column('paid_at', sa.DateTime(), nullable=True),
    sa.Column('shipping_address', sa.JSON(), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['customer_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_orders_customer_id'), 'orders', ['customer_id'], unique=False)
    op.create_index(op.f('ix_orders_order_number'), 'orders', ['order_number'], unique=True)
    op.create_index(op.f('ix_orders_status'), 'orders', ['status'], unique=False)
    op.create_table('product_images',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('product_id', sa.Integer(), nullable=False),
    sa.Column('url', sa.String(length=500), nullable=False),
    sa.Column('alt_text', sa.String(length=300), nullable=True),
    sa.Column('is_primary', sa.Boolean(), nullable=False),
    sa.Column('sort_order', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['product_id'], ['products.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_product_images_product_id'), 'product_images', ['product_id'], unique=False)
    op.create_table('stock_movements',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('product_id', sa.Integer(), nullable=False),
    sa.Column('location_id', sa.Integer(), nullable=False),
    sa.Column('movement_type', sa.Enum('IN', 'OUT_SALE', 'TRANSFER', 'ADJUSTMENT', name='stockmovementtype'), nullable=False),
    sa.Column('qty', sa.Integer(), nullable=False),
    sa.Column('qty_before', sa.Integer(), nullable=False),
    sa.Column('qty_after', sa.Integer(), nullable=False),
    sa.Column('reference_id', sa.Integer(), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ),
    sa.ForeignKeyConstraint(['product_id'], ['products.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('order_items',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('order_id', sa.Integer(), nullable=False),
    sa.Column('product_id', sa.Integer(), nullable=False),
    sa.Column('product_name', sa.String(length=300), nullable=False),
    sa.Column('product_sku', sa.String(length=100), nullable=False),
    sa.Column('qty', sa.Integer(), nullable=False),
    sa.Column('unit_price', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('cost_price', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('margin_pct', sa.Numeric(precision=5, scale=2), nullable=False),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['product_id'], ['products.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_order_items_order_id'), 'order_items', ['order_id'], unique=False)
    op.create_index(op.f('ix_order_items_product_id'), 'order_items', ['product_id'], unique=False)
    op.create_table('order_stock_reservations',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('order_id', sa.Integer(), nullable=False),
    sa.Column('order_item_id', sa.Integer(), nullable=False),
    sa.Column('product_id', sa.Integer(), nullable=False),
    sa.Column('location_id', sa.Integer(), nullable=False),
    sa.Column('qty', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('resolved_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['order_item_id'], ['order_items.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['product_id'], ['products.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('order_item_id', name='uq_order_stock_reservation_item')
    )
    op.create_index('ix_order_stock_reservations_expiration', 'order_stock_reservations', ['status', 'expires_at'], unique=False)
    op.create_index(op.f('ix_order_stock_reservations_order_id'), 'order_stock_reservations', ['order_id'], unique=False)
    # ### end Alembic commands ###

def upgrade():
    bind = op.get_bind()
    current = _schema_signature(bind)
    if not current:
        _create()
        if _schema_signature(bind) != _EXPECTED:
            raise RuntimeError("El DDL inicial no coincide con el esquema historico esperado")
        return
    if current != _EXPECTED:
        raise RuntimeError("Esquema preexistente no coincide con la linea base historica; detener sin modificar")
    # Esquema historico verificado: no crear ni alterar tablas existentes.

def downgrade():
    raise RuntimeError("La linea base inicial no se elimina automaticamente")
