"""Analytics for admins and cafeterias, and courier performance (roadmap Phase 6).

Every endpoint takes the date filters in listing.py: ?range=today|week|month|all
or ?from=yyyy-mm-dd&to=yyyy-mm-dd (campus dates, both included).

GET /api/admin/analytics                 platform totals, daily trend, top items and categories,
                                         cancellations, kitchen and delivery times, ratings by
                                         cafeteria, new vs returning customers. ?format=csv: the daily trend
GET /api/cafeteria/analytics             my kitchen: totals, prep times, stock turnover and waste,
                                         food / cleanliness / delivery ratings, busiest hours and days
GET /api/courier/performance             my deliveries, times, on-time and acceptance rates, rating
GET /api/admin/couriers/performance      every approved rider, ranked. ?sort=deliveries|onTime|rating|
                                         speed|acceptance|earnings, ?format=csv
The numbers are defined at the top of analytics.py.
"""
from flask import Blueprint, jsonify, request

import analytics as a
from auth import current_user, require_role
from common import error
from db import query
from listing import csv_response, period, wants_csv

bp = Blueprint("analytics", __name__)


@bp.get("/admin/analytics")
@require_role("admin")
def admin_analytics():
    p = period("week")
    trend = a.trend(query, p)
    if wants_csv():
        return csv_response(trend, [("date", "Date"), ("orders", "Orders"), ("delivered", "Delivered"),
                                    ("cancelled", "Cancelled"), ("revenue", "Revenue (Rs)")], "daily-trend")
    return jsonify(
        period=p.json(),
        totals=a.totals(query, p),
        trend=trend,
        byVendor=a.by_vendor(query, p),
        topItems=a.top_items(query, p),
        topCategories=a.top_categories(query, p),
        cancellations=a.cancellations(query, p),
        kitchen=a.kitchen_times(query, p),
        delivery=a.delivery_times(query, p),
        ratingsByVendor=a.ratings_by_vendor(query, p),
        customers=a.customers(query, p),
        busiest=a.busiest(query, p),
    )


@bp.get("/cafeteria/analytics")
@require_role("cafeteria")
def cafeteria_analytics():
    vid = current_user()["vendor_id"]
    if not vid:
        return error(404, "No cafeteria is linked to this account yet.")
    p = period("week")
    return jsonify(
        period=p.json(),
        totals=a.totals(query, p, vid),
        trend=a.trend(query, p, vid),
        kitchen=a.kitchen_times(query, p, vid),
        delivery=a.delivery_times(query, p, vid),
        stock=a.stock(query, p, vid),
        ratings=a.ratings(query, p, vendor_id=vid),
        topItems=a.top_items(query, p, vid, limit=5),
        cancellations=a.cancellations(query, p, vid),
        busiest=a.busiest(query, p, vid),
    )


@bp.get("/courier/performance")
@require_role("courier")
def courier_performance():
    me = current_user()["id"]
    p = period("month")
    row = a.courier_rows(query, p, courier_id=me)[0]
    return jsonify(period=p.json(), **row, ratings=a.ratings(query, p, courier_id=me)["delivery"])


LEADERBOARD_CSV = [
    ("rank", "Rank"), ("name", "Rider"), ("deliveries", "Deliveries"), ("earnings", "Earnings (Rs)"),
    ("avgDeliveryMinutes", "Avg accept to deliver (min)"), ("avgTripMinutes", "Avg pickup to drop (min)"),
    ("onTimeRate", "On-time rate"), ("acceptanceRate", "Acceptance rate"), ("accepted", "Accepted"),
    ("declined", "Declined"), ("released", "Released"), ("deliveryRating", "Delivery rating"),
    ("deliveryRatingCount", "Ratings"), ("status", "Account"),
]


@bp.get("/admin/couriers/performance")
@require_role("admin")
def couriers_leaderboard():
    p = period("month")
    rows = a.rank_couriers(a.courier_rows(query, p), request.args.get("sort", "deliveries"))
    if wants_csv():
        return csv_response(rows, LEADERBOARD_CSV, "rider-performance")
    return jsonify(rows)
