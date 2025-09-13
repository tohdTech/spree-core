from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from django.contrib.auth import get_user_model
from django.db.models import Sum, F, Value, DecimalField
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone
from datetime import timedelta
from .models import Order, Product, Payment

@api_view(['GET'])
@permission_classes([IsAdminUser])
def admin_analytics(request):
    User = get_user_model()

    # ---- Introspect field precisions ----
    order_total_field = Order._meta.get_field('total')
    dec_total = DecimalField(
        max_digits=order_total_field.max_digits,
        decimal_places=order_total_field.decimal_places
    )

    order_items_rel = Order._meta.get_field('order_items')
    OrderItem = order_items_rel.related_model
    line_total_field = OrderItem._meta.get_field('line_total')
    dec_line_total = DecimalField(
        max_digits=line_total_field.max_digits,
        decimal_places=line_total_field.decimal_places
    )

    # --- Summary ---
    total_orders = Order.objects.count()
    total_revenue = Order.objects.aggregate(
        total=Coalesce(
            Sum('total'),
            Value(0, output_field=dec_total),
            output_field=dec_total
        )
    )['total']

    total_users = User.objects.count()
    total_products = Product.objects.count()
    total_payments = Payment.objects.count()
    total_verified_payments = Payment.objects.filter(status='verified').count()

    # --- Sales Trend (last 7 days) ---
    today = timezone.now().date()
    last_7_days = [today - timedelta(days=i) for i in range(6, -1, -1)]

    sales_trend_qs = (
        Order.objects
        .filter(created_at__date__gte=last_7_days[0])
        .annotate(day=TruncDate('created_at'))
        .values('day')
        .annotate(
            revenue=Coalesce(
                Sum('total'),
                Value(0, output_field=dec_total),
                output_field=dec_total
            )
        )
        .order_by('day')
    )
    sales_trend_map = {row['day']: float(row['revenue']) for row in sales_trend_qs}
    salesTrend = [{"date": d.isoformat(), "sales": sales_trend_map.get(d, 0.0)} for d in last_7_days]

    # --- Top Products ---
    top_products_qs = (
        Order.objects
        .values('order_items__product__name')
        .annotate(
            sales=Coalesce(
                Sum(F('order_items__line_total')),
                Value(0, output_field=dec_line_total),
                output_field=dec_line_total
            )
        )
        .order_by('-sales')[:5]
    )
    topProducts = [
        {"name": row['order_items__product__name'], "sales": float(row['sales'])}
        for row in top_products_qs if row['order_items__product__name']
    ]

    # --- Category Distribution ---
    category_qs = (
        Order.objects
        .values('order_items__product__category__name')
        .annotate(
            revenue=Coalesce(
                Sum(F('order_items__line_total')),
                Value(0, output_field=dec_line_total),
                output_field=dec_line_total
            )
        )
        .order_by('-revenue')
    )
    categoryDistribution = [
        {"name": row['order_items__product__category__name'], "value": float(row['revenue'])}
        for row in category_qs if row['order_items__product__category__name']
    ]

    # --- Recent Orders (last 10) ---
    recent_qs = list(
        Order.objects.order_by('-created_at')[:10].values(
            "id", "total", "status", "created_at",
            customer=F("user__email")   # fixed: use related field for user email
        )
    )
    for r in recent_qs:
        r["total"] = float(r["total"]) if r["total"] is not None else 0.0

    return Response({
        "timeRange": "all",
        "summary": {
            "totalOrders": total_orders,
            "totalRevenue": float(total_revenue or 0),
            "totalUsers": total_users,
            "totalProducts": total_products,
            "totalPayments": total_payments,
            "verifiedPayments": total_verified_payments,
            "averageOrderValue": float(total_revenue / total_orders) if total_orders > 0 else 0.0,
            "conversionRate": 0.0
        },
        "salesTrend": salesTrend,
        "topProducts": topProducts,
        "categoryDistribution": categoryDistribution,
        "paymentMetrics": {
            "totalPayments": total_payments,
            "verifiedPayments": total_verified_payments,
            "verificationRate": round((total_verified_payments / total_payments) * 100, 2) if total_payments > 0 else 0.0
        },
        "recentOrders": recent_qs
    })
