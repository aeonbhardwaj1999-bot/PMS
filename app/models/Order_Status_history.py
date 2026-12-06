from app.models import OrderStatusHistory


def get_Order_timeline(self,order_id:int):
    return (
        self.db.query(OrderStatusHistory)
        .filter(OrderStatusHistory.order_id==order_id)
        .Order_by(OrderStatusHistory.created_at.asc())
        .all()
    )