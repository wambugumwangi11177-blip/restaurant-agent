"""Owner dishes: cost, price, margin from recipes."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

import auth
import models
from database import get_db
from routers.deps import get_or_create_restaurant
from routers.eleven_owner import _require_owner
from services.dish_cost import dish_cost_map
from services.plate_tracking import plates_report

router = APIRouter(prefix="/eleven/dishes", tags=["eleven-dishes"])


@router.get("")
async def list_dishes(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(auth.get_current_user),
):
    _require_owner(current_user)
    restaurant = get_or_create_restaurant(db, current_user)
    dishes = db.query(models.MenuItem).filter(models.MenuItem.restaurant_id == restaurant.id).order_by(models.MenuItem.name).all()
    plates = plates_report(db, restaurant.id)
    cost_map = dish_cost_map(db, restaurant.id)
    dish_ids = [d.id for d in dishes]
    recipe_ids = set()
    if dish_ids:
        recipe_ids = {
            row[0]
            for row in db.query(models.MenuIngredient.menu_item_id)
            .filter(models.MenuIngredient.menu_item_id.in_(dish_ids))
            .distinct()
            .all()
        }
    out = []
    for dish in dishes:
        cost_cents = cost_map.get(dish.id, int(dish.cost_price or 0))
        price = int(dish.price or 0)
        margin = price - cost_cents if price else None
        margin_pct = round(100.0 * margin / price, 1) if price and margin is not None else None
        has_recipe = dish.id in recipe_ids
        out.append(
            {
                "id": dish.id,
                "name": dish.name,
                "category": dish.category,
                "price_cents": price,
                "cost_cents": cost_cents,
                "cost_source": "recipe" if has_recipe else "manual",
                "margin_cents": margin,
                "margin_pct": margin_pct,
            }
        )
    return {"dishes": out, "plates": plates}