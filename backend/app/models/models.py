"""
Modelos de base de datos — HJStoreVP
Todos los modelos en un solo módulo para facilitar las migraciones de Alembic.
"""
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Optional
from sqlalchemy import (
    String, Text, Boolean, Integer, BigInteger, Numeric, DateTime,
    ForeignKey, Enum, JSON, Index, UniqueConstraint,
    func, event
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.session import Base
import enum


# ─── ENUMS ──────────────────────────────────────────────────────────────────

class UserRole(str, enum.Enum):
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    SELLER = "seller"       # Vendedor de punto físico
    CUSTOMER = "customer"   # Cliente de tienda web


class LocationType(str, enum.Enum):
    WEB = "web"
    PHYSICAL = "physical"


class OrderStatus(str, enum.Enum):
    PENDING = "pending"           # Creada, esperando pago
    PAID = "paid"                 # Pago confirmado
    PREPARING = "preparing"       # En preparación
    SHIPPED = "shipped"           # Enviada
    DELIVERED = "delivered"       # Entregada
    CANCELLED = "cancelled"       # Cancelada
    REFUNDED = "refunded"         # Reembolsada


class OrderChannel(str, enum.Enum):
    WEB = "web"
    PHYSICAL = "physical"


class StockMovementType(str, enum.Enum):
    IN = "in"               # Ingreso de mercancía
    OUT_SALE = "out_sale"   # Salida por venta
    TRANSFER = "transfer"   # Transferencia entre puntos
    ADJUSTMENT = "adjustment"  # Ajuste manual


# ─── MODELO BASE ────────────────────────────────────────────────────────────

class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )


# ─── LOCATIONS (Puntos físicos + tienda web) ────────────────────────────────

class Location(Base, TimestampMixin):
    __tablename__ = "locations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    type: Mapped[LocationType] = mapped_column(
        Enum(LocationType), nullable=False, default=LocationType.PHYSICAL
    )
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Relaciones
    users: Mapped[list["User"]] = relationship("User", back_populates="location")
    inventory: Mapped[list["Inventory"]] = relationship("Inventory", back_populates="location")
    orders: Mapped[list["Order"]] = relationship("Order", back_populates="location")
    stock_movements: Mapped[list["StockMovement"]] = relationship("StockMovement", back_populates="location")

    def __repr__(self):
        return f"<Location {self.name} ({self.type})>"


# ─── USERS ──────────────────────────────────────────────────────────────────

class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole), nullable=False, default=UserRole.CUSTOMER
    )
    phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # Baja lógica: conserva FKs y auditoría

    # Solo para vendedores físicos
    location_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True
    )

    # Relaciones
    location: Mapped[Optional["Location"]] = relationship("Location", back_populates="users")
    orders: Mapped[list["Order"]] = relationship("Order", back_populates="customer")
    addresses: Mapped[list["Address"]] = relationship("Address", back_populates="user")

    def __repr__(self):
        return f"<User {self.email} ({self.role})>"


class DataConsent(Base):
    __tablename__ = "data_consents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    policy_version: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_text: Mapped[str] = mapped_column(Text, nullable=False)
    accepted_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    ip_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class SecurityAuditEvent(Base):
    __tablename__ = "security_audit_events"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, 'sqlite'), primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    actor_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    resource: Mapped[str] = mapped_column(String(40), nullable=False)
    target_id: Mapped[Optional[str]] = mapped_column(String(70), nullable=True)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    signature: Mapped[str] = mapped_column(String(64), nullable=False)
    __table_args__ = (
        Index("ix_security_audit_time", "created_at", "id"),
        Index("ix_security_audit_actor_time", "actor_id", "created_at"),
        Index("ix_security_audit_action_time", "action", "created_at"),
    )


class UserMFASettings(Base):
    __tablename__ = "user_mfa_settings"
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    secret_ciphertext: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    pending_secret_ciphertext: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recovery_hashes: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_totp_step: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class Address(Base, TimestampMixin):
    __tablename__ = "addresses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    label: Mapped[str] = mapped_column(String(100), default="Casa")
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str] = mapped_column(String(50), nullable=False)
    address_line1: Mapped[str] = mapped_column(String(300), nullable=False)
    address_line2: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    department: Mapped[str] = mapped_column(String(100), nullable=False)
    postal_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)

    user: Mapped["User"] = relationship("User", back_populates="addresses")


# ─── CATEGORIES ─────────────────────────────────────────────────────────────

class Category(Base, TimestampMixin):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(220), unique=True, nullable=False, index=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    parent_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    # Relaciones
    parent: Mapped[Optional["Category"]] = relationship("Category", remote_side="Category.id")
    children: Mapped[list["Category"]] = relationship("Category", back_populates="parent")
    products: Mapped[list["Product"]] = relationship("Product", back_populates="category")

    def __repr__(self):
        return f"<Category {self.name}>"


# ─── CONFIGURACIÓN PÚBLICA DE LA TIENDA ─────────────────────────────────────
class StorefrontSettings(Base):
    """Configuración comercial, nunca secretos ni credenciales de proveedores."""
    __tablename__ = "storefront_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    settings_data: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_by: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )


# ─── HOMEPAGE VISUAL LAYOUT (RELATIONAL MIRROR) ─────────────────────────────
# Legacy storefront_settings.settings_data remains the compatibility read model.
# New rows track editable visual blocks/slides by publication scope.
class StorefrontVisualBlock(Base):
    __tablename__ = "storefront_visual_blocks"
    __table_args__ = (
        UniqueConstraint("storefront_id", "scope", "block_key", name="uq_visual_block_scope_key"),
        Index("ix_visual_block_scope_position", "storefront_id", "scope", "position"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    storefront_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("storefront_settings.id", ondelete="CASCADE"), nullable=False
    )
    scope: Mapped[str] = mapped_column(String(70), nullable=False)  # published, draft, history:<id>
    block_key: Mapped[str] = mapped_column(String(110), nullable=False)
    block_type: Mapped[str] = mapped_column(String(40), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    configuration: Mapped[dict] = mapped_column(JSON, nullable=False)
    items: Mapped[list["StorefrontVisualSlide"]] = relationship(
        "StorefrontVisualSlide", back_populates="block",
        cascade="all, delete-orphan", passive_deletes=True,
        order_by="StorefrontVisualSlide.position",
    )


class StorefrontVisualSlide(Base):
    __tablename__ = "storefront_visual_slides"
    __table_args__ = (
        UniqueConstraint("block_id", "position", name="uq_visual_slide_position"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    block_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("storefront_visual_blocks.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    image_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    mobile_image_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    title: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    link: Mapped[str] = mapped_column(String(300), nullable=False, default="/catalogo")
    configuration: Mapped[dict] = mapped_column(JSON, nullable=False)
    block: Mapped["StorefrontVisualBlock"] = relationship(
        "StorefrontVisualBlock", back_populates="items"
    )


# ─── PRODUCTS ───────────────────────────────────────────────────────────────

class Product(Base, TimestampMixin):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    slug: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    sku: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    category_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # Una variante es una referencia vendible con SKU y stock propios.
    # El producto padre se usa para exhibición y no es vendible cuando tiene variantes.
    parent_product_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    variant_options: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    variants: Mapped[list["Product"]] = relationship(
        "Product", back_populates="parent_product", foreign_keys="Product.parent_product_id"
    )
    parent_product: Mapped[Optional["Product"]] = relationship(
        "Product", back_populates="variants", remote_side="Product.id",
        foreign_keys=[parent_product_id],
    )

    # Precios
    cost_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0, active_history=True)
    margin_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=0, active_history=True)
    # Precio de venta = cost_price * (1 + margin_pct / 100) — calculado en la app
    sale_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=0, active_history=True)

    # Stock global (suma de todos los puntos)
    stock_min_alert: Mapped[int] = mapped_column(Integer, default=5)

    # Estado
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    featured: Mapped[bool] = mapped_column(Boolean, default=False)

    # Atributos extra (talla, color, etc.)
    attributes: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    # Relaciones
    category: Mapped[Optional["Category"]] = relationship("Category", back_populates="products")
    images: Mapped[list["ProductImage"]] = relationship(
        "ProductImage", back_populates="product", cascade="all, delete-orphan"
    )
    inventory: Mapped[list["Inventory"]] = relationship(
        "Inventory", back_populates="product", cascade="all, delete-orphan"
    )
    order_items: Mapped[list["OrderItem"]] = relationship("OrderItem", back_populates="product")
    stock_movements: Mapped[list["StockMovement"]] = relationship("StockMovement", back_populates="product")

    def calculate_sale_price(self) -> Decimal:
        """Calcula el precio de venta según costo + margen."""
        return self.cost_price * (1 + self.margin_pct / 100)

    def __repr__(self):
        return f"<Product {self.sku} — {self.name}>"


class ProductImage(Base):
    __tablename__ = "product_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    alt_text: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    product: Mapped["Product"] = relationship("Product", back_populates="images")


class ProductQualityReview(Base):
    """Human merchandising decision; never changes product availability or stock."""
    __tablename__ = "product_quality_reviews"

    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="needs_changes")
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewed_by: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class ProductQualityReviewEvent(Base):
    """Append-only editorial decision trail for accountability."""
    __tablename__ = "product_quality_review_events"
    __table_args__ = (Index("ix_quality_events_product_time", "product_id", "reviewed_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewed_by: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


# ─── INVENTORY ──────────────────────────────────────────────────────────────

class Inventory(Base, TimestampMixin):
    """Stock por producto por ubicación."""
    __tablename__ = "inventory"
    __table_args__ = (
        UniqueConstraint("product_id", "location_id", name="uq_product_location"),
        Index("ix_inventory_product", "product_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    location_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("locations.id", ondelete="CASCADE"), nullable=False
    )
    qty_available: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    qty_reserved: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # En carrito

    @property
    def qty_real(self) -> int:
        return self.qty_available - self.qty_reserved

    # Relaciones
    product: Mapped["Product"] = relationship("Product", back_populates="inventory")
    location: Mapped["Location"] = relationship("Location", back_populates="inventory")


class StockMovement(Base):
    """Auditoría de todos los movimientos de stock."""
    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("products.id"), nullable=False)
    location_id: Mapped[int] = mapped_column(Integer, ForeignKey("locations.id"), nullable=False)
    movement_type: Mapped[StockMovementType] = mapped_column(Enum(StockMovementType), nullable=False)
    qty: Mapped[int] = mapped_column(Integer, nullable=False)   # + entrada / - salida
    qty_before: Mapped[int] = mapped_column(Integer, nullable=False)
    qty_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # order_id si aplica
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    product: Mapped["Product"] = relationship("Product", back_populates="stock_movements")
    location: Mapped["Location"] = relationship("Location", back_populates="stock_movements")


# ─── ORDERS ─────────────────────────────────────────────────────────────────

class Order(Base, TimestampMixin):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_number: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    # NULL para pedidos históricos y ventas físicas. Para pedidos web nuevos,
    # (customer_id, idempotency_key) es único en MariaDB.
    __table_args__ = (
        UniqueConstraint("customer_id", "idempotency_key", name="uq_orders_customer_idempotency"),
    )
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    idempotency_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Cliente (nullable para ventas físicas anónimas)
    customer_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # Canal y punto de venta
    channel: Mapped[OrderChannel] = mapped_column(
        Enum(OrderChannel), nullable=False, default=OrderChannel.WEB
    )
    location_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("locations.id", ondelete="SET NULL"), nullable=True
    )

    # Estado
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus), nullable=False, default=OrderStatus.PENDING, index=True, active_history=True
    )

    # Montos
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    shipping_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    total_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)  # Para calcular ganancia

    # Pago
    payment_method: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    payment_ref: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Envío (solo web)
    shipping_address: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relaciones
    customer: Mapped[Optional["User"]] = relationship("User", back_populates="orders")
    location: Mapped[Optional["Location"]] = relationship("Location", back_populates="orders")
    items: Mapped[list["OrderItem"]] = relationship(
        "OrderItem", back_populates="order", cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<Order #{self.order_number} {self.status}>"


class WompiPaymentAttempt(Base):
    """Identidad persistente de una transacción consultada en Wompi.

    Las observaciones son evidencia, no autorización para liberar stock.
    """
    __tablename__ = "wompi_payment_attempts"
    __table_args__ = (
        UniqueConstraint("environment", "transaction_id", name="uq_wompi_attempt_identity"),
        Index("ix_wompi_attempt_order", "order_id"),
        Index("ix_wompi_attempt_review", "needs_review", "last_seen_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    transaction_id: Mapped[str] = mapped_column(String(128), nullable=False)
    order_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True
    )
    reference: Mapped[str] = mapped_column(String(255), nullable=False)
    amount_in_cents: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(String(3), nullable=True)
    last_observed_status: Mapped[str] = mapped_column(String(32), nullable=False)
    last_outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class WompiPaymentObservation(Base):
    """Observación inmutable de estado y resultado local; sin payload ni datos de tarjeta."""
    __tablename__ = "wompi_payment_observations"
    __table_args__ = (
        UniqueConstraint("fingerprint", name="uq_wompi_observation_fingerprint"),
        Index("ix_wompi_observation_attempt", "attempt_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    attempt_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("wompi_payment_attempts.id", ondelete="RESTRICT"), nullable=False
    )
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    # Identidad interna del operador que consultó; sin FK para conservar auditoría.
    actor_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    observed_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    observed_amount: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    observed_currency: Mapped[Optional[str]] = mapped_column(String(3), nullable=True)
    provider_status: Mapped[str] = mapped_column(String(32), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id"), nullable=False, index=True
    )
    product_name: Mapped[str] = mapped_column(String(300), nullable=False)  # Snapshot
    product_sku: Mapped[str] = mapped_column(String(100), nullable=False)   # Snapshot
    qty: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    cost_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    margin_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)

    @property
    def line_total(self) -> Decimal:
        return self.unit_price * self.qty

    @property
    def gross_profit(self) -> Decimal:
        return (self.unit_price - self.cost_price) * self.qty

    order: Mapped["Order"] = relationship("Order", back_populates="items")
    product: Mapped["Product"] = relationship("Product", back_populates="order_items")


class OrderStockReservation(Base):
    """Asignación exacta de inventario por línea de pedido web.

    HELD: qty_available ya está descontado; COMMITTED: venta pagada;
    RELEASED: stock devuelto a la ubicación original una sola vez.
    Se gestiona desde app.services.stock_reservations.
    """
    __tablename__ = "order_stock_reservations"
    __table_args__ = (
        UniqueConstraint("order_item_id", name="uq_order_stock_reservation_item"),
        Index("ix_order_stock_reservations_expiration", "status", "expires_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order_item_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("order_items.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id"), nullable=False
    )
    location_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("locations.id"), nullable=False
    )
    qty: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="held")
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class ShippingRate(Base, TimestampMixin):
    """Tarifa comercial configurada, no cotización automática de transportadora.

    El costo que se cobra se obtiene SIEMPRE del servidor.
    Una ciudad nula aplica a todo un departamento.
    """
    __tablename__ = "shipping_rates"
    __table_args__ = (
        Index("ix_shipping_rates_region", "department_key", "city_key", "active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    department: Mapped[str] = mapped_column(String(100), nullable=False)
    department_key: Mapped[str] = mapped_column(String(100), nullable=False)
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    city_key: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    carrier: Mapped[str] = mapped_column(String(120), nullable=False)
    service: Mapped[str] = mapped_column(String(120), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    days_min: Mapped[int] = mapped_column(Integer, nullable=False)
    days_max: Mapped[int] = mapped_column(Integer, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


# ─── DESPACHOS Y SEGUIMIENTO WEB ────────────────────────────────────────────
class Shipment(Base, TimestampMixin):
    """Un envío gestionado internamente por pedido web, sin sincronización
    externa de transportadora. Se conserva la trazabilidad de cada transición.
    """
    __tablename__ = "shipments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"),
        unique=True, nullable=False, index=True,
    )
    carrier: Mapped[str] = mapped_column(String(120), nullable=False)
    service: Mapped[str] = mapped_column(String(120), nullable=False)
    tracking_number: Mapped[str] = mapped_column(String(150), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="dispatched")
    dispatched_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    events: Mapped[list["ShipmentEvent"]] = relationship(
        "ShipmentEvent", back_populates="shipment", cascade="all, delete-orphan",
        order_by="ShipmentEvent.id",
    )


class ShipmentEvent(Base):
    """Historial inmutable de novedades registradas por la administración."""
    __tablename__ = "shipment_events"
    __table_args__ = (Index("ix_shipment_events_shipment_created", "shipment_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    shipment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("shipments.id", ondelete="CASCADE"), nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_by_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    shipment: Mapped["Shipment"] = relationship("Shipment", back_populates="events")


# ─── NOTIFICACIONES DE CLIENTES ──────────────────────────────────────────────
class CustomerNotification(Base):
    """Bandeja de salida transaccional: se inserta con el cambio de negocio.

    No almacena credenciales SMTP ni contenido HTML sensible. La clave del
    evento es única para no crear avisos duplicados tras webhooks repetidos.
    """
    __tablename__ = "customer_notifications"
    __table_args__ = (
        UniqueConstraint("event_key", name="uq_customer_notification_event"),
        Index("ix_customer_notification_queue", "status", "next_attempt_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    event_key: Mapped[str] = mapped_column(String(180), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    recipient: Mapped[str] = mapped_column(String(254), nullable=False)
    subject: Mapped[str] = mapped_column(String(220), nullable=False)
    context: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    lease_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


# ─── POSVENTA: SOLICITUDES Y MOVIMIENTOS AUDITADOS ──────────────────────────
class PostSaleCase(Base, TimestampMixin):
    """Caso de devolución o incidencia. No realiza reembolsos por sí mismo."""
    __tablename__ = "post_sale_cases"
    __table_args__ = (
        Index("ix_post_sale_cases_order_status", "order_id", "status"),
        UniqueConstraint("refund_reference", name="uq_post_sale_refund_reference"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order_item_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("order_items.id"), nullable=True
    )
    customer_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(28), nullable=False, default="submitted")
    refund_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    refund_status: Mapped[str] = mapped_column(String(28), nullable=False, default="not_requested")
    refund_reference: Mapped[Optional[str]] = mapped_column(String(180), nullable=True)
    refund_recorded_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    restocked_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    restock_location_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("locations.id"), nullable=True
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    events: Mapped[list["PostSaleEvent"]] = relationship(
        "PostSaleEvent", back_populates="case", cascade="all, delete-orphan",
        order_by="PostSaleEvent.id"
    )


class PostSaleEvent(Base):
    """Auditoría append-only de estados, notas y reembolsos externos."""
    __tablename__ = "post_sale_events"
    __table_args__ = (
        Index("ix_post_sale_events_case_date", "case_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("post_sale_cases.id", ondelete="CASCADE"), nullable=False
    )
    actor_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(48), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False
    )

    case: Mapped["PostSaleCase"] = relationship("PostSaleCase", back_populates="events")


# ─── DOCUMENTOS COMERCIALES INTERNOS ─────────────────────────────────────────
class CommercialDocument(Base):
    """Comprobante interno o borrador de nota crédito.

    IMPORTANTE: no constituye factura electrónica ni nota crédito validada
    por la DIAN; no crea CUFE/CUDE, rangos oficiales ni firma digital.
    Los documentos se derivan de snapshots históricos del pedido.
    """
    __tablename__ = "commercial_documents"
    __table_args__ = (
        UniqueConstraint("document_type", "order_id", "post_sale_case_id",
                         name="uq_commercial_document_source"),
        Index("ix_commercial_documents_order", "order_id", "document_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_type: Mapped[str] = mapped_column(String(30), nullable=False)
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    post_sale_case_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("post_sale_cases.id"), nullable=True, unique=True
    )
    internal_reference: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(25), nullable=False, default="internal")
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_by_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class CommercialDocumentEvent(Base):
    """Bitácora append-only de gestión documental interna."""
    __tablename__ = "commercial_document_events"
    __table_args__ = (Index("ix_document_events_document", "document_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("commercial_documents.id", ondelete="CASCADE"),
        nullable=False
    )
    actor_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


# ─── PREPARACIÓN TRIBUTARIA (NO EMISIÓN ELECTRÓNICA) ─────────────────────────
class TaxIssuerProfile(Base):
    """Datos preliminares del emisor, sin credenciales ni habilitación DIAN."""
    __tablename__ = "tax_issuer_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    tax_id: Mapped[str] = mapped_column(String(20), nullable=False)
    verification_digit: Mapped[Optional[str]] = mapped_column(String(1), nullable=True)
    person_type: Mapped[str] = mapped_column(String(20), nullable=False)
    tax_regime: Mapped[str] = mapped_column(String(60), nullable=False)
    fiscal_responsibilities: Mapped[list] = mapped_column(JSON, nullable=False)
    economic_activities: Mapped[list] = mapped_column(JSON, nullable=False)
    fiscal_address: Mapped[str] = mapped_column(String(350), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    department: Mapped[str] = mapped_column(String(100), nullable=False)
    contact_email: Mapped[str] = mapped_column(String(254), nullable=False)
    operation_mode: Mapped[str] = mapped_column(String(30), nullable=False)
    provider_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    readiness_status: Mapped[str] = mapped_column(String(30), nullable=False, default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class ProductTaxProfile(Base):
    """Clasificación tributaria pendiente de verificación por contador.

    No altera prices, sale_price, pedidos, IVA o comprobantes históricos.
    """
    __tablename__ = "product_tax_profiles"
    __table_args__ = (
        UniqueConstraint("product_id", name="uq_product_tax_profiles_product"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    tax_treatment: Mapped[str] = mapped_column(String(25), nullable=False)
    tariff_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    tax_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric(7, 4), nullable=True)
    accounting_note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    reviewed_by_accountant: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


# ─── CUPONES COMERCIALES (DESCUENTOS DEL CHECKOUT WEB) ──────────────────────
class PromotionCoupon(Base, TimestampMixin):
    __tablename__ = "promotion_coupons"
    __table_args__ = (UniqueConstraint("code", name="uq_promotion_coupon_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(240), nullable=True)
    discount_type: Mapped[str] = mapped_column(String(16), nullable=False)
    discount_value: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    maximum_discount: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    minimum_subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    max_uses: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    max_uses_per_customer: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    starts_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class CouponRedemption(Base):
    """Aplicación única por pedido, incluye reservas PENDING.

    Pedidos cancelados no consumen límite; confirmados sí.
    """
    __tablename__ = "coupon_redemptions"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_coupon_redemption_order"),
        Index("ix_coupon_redemptions_coupon_customer", "coupon_id", "customer_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    coupon_id: Mapped[int] = mapped_column(Integer, ForeignKey("promotion_coupons.id"), nullable=False)
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    customer_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    code_snapshot: Mapped[str] = mapped_column(String(32), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


# ─── FIDELIZACIÓN Y RECUPERACIÓN DE CARRITO (OPT-IN) ────────────────────────
class CustomerEngagementPreference(Base):
    __tablename__ = "customer_engagement_preferences"
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    recovery_email_opt_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    marketing_email_opt_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class SavedCustomerCart(Base):
    __tablename__ = "saved_customer_carts"
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # Solo IDs y cantidades, sin precio ni datos privados del navegador.
    items: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    recovered_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class CartRecoveryNotice(Base):
    __tablename__ = "cart_recovery_notices"
    __table_args__ = (
        UniqueConstraint("user_id", "cart_revision", name="uq_recovery_revision"),
        Index("ix_cart_recovery_due", "status", "due_at"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    cart_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(22), nullable=False, default="scheduled")
    due_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class LoyaltyLedger(Base):
    """Puntos por transacciones, no saldo editable; earn y reversal auditables."""
    __tablename__ = "loyalty_ledger"
    __table_args__ = (UniqueConstraint("event_key", name="uq_loyalty_ledger_event"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    event_key: Mapped[str] = mapped_column(String(140), nullable=False)
    points_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(24), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


# ─── CASH REGISTER / POS SHIFTS ──────────────────────────────────────────────

class CashSession(Base):
    """Turno de caja de un punto físico, con saldo inicial y arqueo final."""
    __tablename__ = "cash_sessions"
    __table_args__ = (
        Index("ix_cash_sessions_location_status", "location_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    location_id: Mapped[int] = mapped_column(Integer, ForeignKey("locations.id"), nullable=False)
    opened_by: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    closed_by: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="open")
    opening_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    closing_counted: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    expected_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    difference: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    opening_note: Mapped[Optional[str]] = mapped_column(String(500))
    closing_note: Mapped[Optional[str]] = mapped_column(String(500))
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class CashMovement(Base):
    """Movimientos inmutables: ingreso, gasto, retiro o venta en efectivo."""
    __tablename__ = "cash_movements"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_cash_movement_order"),
        Index("ix_cash_movements_session_id", "session_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(Integer, ForeignKey("cash_sessions.id"), nullable=False)
    order_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("orders.id"), nullable=True)
    movement_type: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    note: Mapped[str] = mapped_column(String(500), nullable=False)
    created_by: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
