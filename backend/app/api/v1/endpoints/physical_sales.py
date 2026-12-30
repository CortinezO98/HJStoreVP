"""
Endpoint de ventas físicas.
Los vendedores de cada punto físico registran ventas aquí.
El stock se descuenta automáticamente del punto y del global.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import text, update
from typing import List, Optional
from datetime import datetime
from decimal import Decimal
import secrets
import string

from app.db.session import get_db
from app.core.deps import get_current_user, require_seller
from app.models.models import (
    User, UserRole, Order, OrderItem, OrderStatus, OrderChannel,
    Product, Inventory, Location, LocationType, StockMovement, StockMovementType, CashSession, CashMovement
)
from app.schemas.schemas import OrderOut
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import update

router = APIRouter(prefix="/physical-sales", tags=["Ventas Físicas"])


# ── Schemas ──────────────────────────────────────────────────────────────────

class SaleItemIn(BaseModel):
    product_id: int = Field(gt=0)
    qty: int = Field(gt=0)


class PhysicalSaleIn(BaseModel):
    items: List[SaleItemIn] = Field(min_length=1)
    location_id: Optional[int] = None   # Admin puede especificar; vendedor usa el suyo
    notes: Optional[str] = None
    customer_name: Optional[str] = None  # Nombre del cliente (opcional)

    @model_validator(mode="after")
    def unique_products(self):
        product_ids = [item.product_id for item in self.items]
        if len(set(product_ids)) != len(product_ids):
            raise ValueError("Un producto no puede aparecer dos veces en la venta")
        return self


class SaleItemOut(BaseModel):
    product_id: int
    product_name: str
    product_sku: str
    qty: int
    unit_price: float
    cost_price: float
    line_total: float
    gross_profit: float

    model_config = {"from_attributes": True}


class PhysicalSaleOut(BaseModel):
    id: int
    order_number: str
    location_id: int
    location_name: str
    status: str
    subtotal: float
    total_amount: float
    gross_profit: float
    notes: Optional[str]
    items: List[SaleItemOut]
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Helpers ───────────────────────────────────────────────────────────────────

def generate_order_number() -> str:
    # Non-predictable reference, with a much larger collision space.
    # The UNIQUE constraint on orders.order_number is still authoritative.
    alphabet = string.ascii_uppercase + string.digits
    suffix = "".join(secrets.choice(alphabet) for _ in range(16))
    return f"FIS-{datetime.now().strftime('%Y%m%d')}-{suffix}"


def discount_stock(
    db: Session,
    product_id: int,
    location_id: int,
    qty: int,
    order_id: int,
    user_id: int,
):
    """Descuenta stock del punto físico. Registra movimiento de auditoría."""
    inv = db.query(Inventory).filter(
        Inventory.product_id == product_id,
        Inventory.location_id == location_id,
    ).first()

    if not inv:
        raise HTTPException(
            status_code=400,
            detail=f"No hay registro de inventario para el producto {product_id} en este punto"
        )

    if inv.qty_available < qty:
        product = db.query(Product).filter(Product.id == product_id).first()
        raise HTTPException(
            status_code=400,
            detail=f"Stock insuficiente para '{product.name if product else product_id}'. "
                   f"Disponible: {inv.qty_available}, solicitado: {qty}"
        )

    updated = db.execute(
        update(Inventory)
        .where(
            Inventory.id == inv.id,
            Inventory.qty_available >= qty,
            Inventory.qty_available >= 0,
        )
        .values(qty_available=Inventory.qty_available - qty)
    )
    if updated.rowcount != 1:
        raise HTTPException(status_code=400, detail="Stock insuficiente; vuelve a consultar el inventario")
    db.refresh(inv)
    qty_before = inv.qty_available + qty

    db.add(StockMovement(
        product_id=product_id,
        location_id=location_id,
        movement_type=StockMovementType.OUT_SALE,
        qty=-qty,
        qty_before=qty_before,
        qty_after=inv.qty_available,
        reference_id=order_id,
        notes=f"Venta física orden #{order_id}",
        created_by=user_id,
        created_at=datetime.utcnow(),
    ))


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("", response_model=PhysicalSaleOut, status_code=status.HTTP_201_CREATED)
def create_physical_sale(
    data: PhysicalSaleIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_seller),
):
    """
    Registra una venta en un punto físico.
    - Vendedor: usa su location_id asignado automáticamente.
    - Admin: puede especificar cualquier location_id.
    """
    # Determinar ubicación
    if current_user.role == UserRole.SELLER:
        if not current_user.location_id:
            raise HTTPException(
                status_code=400,
                detail="No tienes un punto físico asignado. Contacta al administrador."
            )
        location_id = current_user.location_id
    else:
        # Admin o Super Admin
        if not data.location_id:
            raise HTTPException(
                status_code=400,
                detail="Debes especificar el location_id para la venta"
            )
        location_id = data.location_id

    # Validar ubicación
    location = db.query(Location).filter(
        Location.id == location_id,
        Location.active == True,
        Location.type == LocationType.PHYSICAL,
    ).first()
    if not location:
        raise HTTPException(status_code=404, detail="Punto físico no encontrado, inactivo o no es sede física")

    if not data.items:
        raise HTTPException(status_code=400, detail="La venta debe tener al menos un producto")

    # Cargar productos
    product_ids = [item.product_id for item in data.items]
    products = {
        p.id: p for p in db.query(Product).filter(
            Product.id.in_(product_ids),
            Product.active == True,
        ).all()
    }

    # Validar que todos los productos existen
    for item in data.items:
        if item.product_id not in products:
            raise HTTPException(
                status_code=404,
                detail=f"Producto ID {item.product_id} no encontrado o inactivo"
            )
        if item.qty <= 0:
            raise HTTPException(
                status_code=400,
                detail=f"La cantidad debe ser mayor a 0"
            )

    # En productos con variantes cada referencia física tiene su propio ID.
    existing_parents = db.query(Product.parent_product_id).filter(
        Product.parent_product_id.in_(product_ids)
    ).distinct().all()
    if existing_parents:
        raise HTTPException(status_code=409, detail="Selecciona la variante de producto que se venderá")
    child_parent_ids = {p.parent_product_id for p in products.values() if p.parent_product_id}
    if child_parent_ids:
        parents = {pid for (pid,) in db.query(Product.id).filter(
            Product.id.in_(child_parent_ids), Product.active.is_(True)
        ).all()}
        if parents != child_parent_ids:
            raise HTTPException(status_code=409, detail="Producto base inactivo")

    parent_names = {}
    if child_parent_ids:
        parent_names = dict(db.query(Product.id, Product.name).filter(
            Product.id.in_(child_parent_ids)
        ).all())

    # Calcular totales
    subtotal = Decimal("0")
    total_cost = Decimal("0")

    for item in data.items:
        p = products[item.product_id]
        subtotal += p.sale_price * item.qty
        total_cost += p.cost_price * item.qty

    # Crear la orden
    order = Order(
        order_number=generate_order_number(),
        channel=OrderChannel.PHYSICAL,
        location_id=location_id,
        status=OrderStatus.PAID,          # Las ventas físicas son pagadas al instante
        subtotal=subtotal,
        discount_amount=Decimal("0"),
        shipping_amount=Decimal("0"),
        total_amount=subtotal,
        total_cost=total_cost,
        payment_method="efectivo",
        paid_at=datetime.utcnow(),
        notes=data.notes,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db.add(order)
    db.flush()  # Para obtener order.id

    # Crear items y descontar stock
    order_items = []
    for item in data.items:
        p = products[item.product_id]
        oi = OrderItem(
            order_id=order.id,
            product_id=p.id,
            product_name=f"{parent_names[p.parent_product_id]} — {p.name}" if p.parent_product_id else p.name,
            product_sku=p.sku,
            qty=item.qty,
            unit_price=p.sale_price,
            cost_price=p.cost_price,
            margin_pct=p.margin_pct,
        )
        db.add(oi)
        order_items.append(oi)

        # Descontar stock del punto físico
        discount_stock(db, p.id, location_id, item.qty, order.id, current_user.id)

    # Si existe un turno de caja activo, la venta en efectivo queda asociada
    # a ese turno dentro de la MISMA transacción de la venta y el inventario.
    cash_session = db.query(CashSession).filter(
        CashSession.location_id == location_id,
        CashSession.status == "open",
    ).with_for_update().first()
    if cash_session:
        db.add(CashMovement(
            session_id=cash_session.id,
            order_id=order.id,
            movement_type="sale",
            amount=subtotal,
            note=f"Venta física {order.order_number}",
            created_by=current_user.id,
        ))

    db.commit()
    db.refresh(order)

    # Construir respuesta
    gross_profit = float(subtotal - total_cost)

    return PhysicalSaleOut(
        id=order.id,
        order_number=order.order_number,
        location_id=location_id,
        location_name=location.name,
        status=order.status.value,
        subtotal=float(subtotal),
        total_amount=float(subtotal),
        gross_profit=gross_profit,
        notes=order.notes,
        items=[
            SaleItemOut(
                product_id=oi.product_id,
                product_name=oi.product_name,
                product_sku=oi.product_sku,
                qty=oi.qty,
                unit_price=float(oi.unit_price),
                cost_price=float(oi.cost_price),
                line_total=float(oi.unit_price * oi.qty),
                gross_profit=float((oi.unit_price - oi.cost_price) * oi.qty),
            )
            for oi in order_items
        ],
        created_at=order.created_at,
    )


@router.get("", response_model=List[PhysicalSaleOut])
def list_physical_sales(
    location_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_seller),
):
    """
    Lista ventas físicas.
    - Vendedor: solo ve las de su punto.
    - Admin: puede filtrar por punto o ver todas.
    """
    q = db.query(Order).filter(
        Order.channel == OrderChannel.PHYSICAL
    ).options(joinedload(Order.items))

    if current_user.role == UserRole.SELLER:
        q = q.filter(Order.location_id == current_user.location_id)
    elif location_id:
        q = q.filter(Order.location_id == location_id)

    orders = q.order_by(Order.created_at.desc()).limit(100).all()

    result = []
    for order in orders:
        loc = db.query(Location).filter(Location.id == order.location_id).first()
        profit = float(order.total_amount - order.total_cost)
        result.append(PhysicalSaleOut(
            id=order.id,
            order_number=order.order_number,
            location_id=order.location_id,
            location_name=loc.name if loc else "Desconocido",
            status=order.status.value,
            subtotal=float(order.subtotal),
            total_amount=float(order.total_amount),
            gross_profit=profit,
            notes=order.notes,
            items=[
                SaleItemOut(
                    product_id=oi.product_id,
                    product_name=oi.product_name,
                    product_sku=oi.product_sku,
                    qty=oi.qty,
                    unit_price=float(oi.unit_price),
                    cost_price=float(oi.cost_price),
                    line_total=float(oi.unit_price * oi.qty),
                    gross_profit=float((oi.unit_price - oi.cost_price) * oi.qty),
                )
                for oi in order.items
            ],
            created_at=order.created_at,
        ))
    return result


@router.get("/my-stock")
def my_stock(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_seller),
):
    """
    Stock disponible en el punto del vendedor.
    Útil para que el vendedor sepa qué puede vender.
    """
    if current_user.role != UserRole.SELLER:
        raise HTTPException(status_code=403, detail="Solo para vendedores de punto físico")

    if not current_user.location_id:
        raise HTTPException(status_code=400, detail="No tienes punto físico asignado")

    results = db.execute(text("""
        SELECT
            p.id, p.name, p.sku, p.sale_price,
            i.qty_available,
            pi.url as primary_image
        FROM products p
        JOIN inventory i ON i.product_id = p.id AND i.location_id = :loc_id
        LEFT JOIN product_images pi ON pi.product_id = p.id AND pi.is_primary = 1
        WHERE p.active = 1
        ORDER BY p.name
    """), {"loc_id": current_user.location_id}).fetchall()

    return [
        {
            "product_id": r[0],
            "name": r[1],
            "sku": r[2],
            "sale_price": float(r[3]),
            "qty_available": r[4],
            "primary_image": r[5],
        }
        for r in results
    ]
