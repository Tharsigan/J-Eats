---
id: food
title: Food, menus and dietary labels
roles: all
source_files: backend/routes/menu.py, backend/catalog.py, backend/diet.py, database/migrations/007_customer_preferences_ratings.sql, components/food/FoodCard.tsx
last_verified: 2026-12-09
---

## Browsing food
Explore Food (/customer/explore) lists every menu item with its cafeteria, price in Sri Lankan rupees (LKR, shown as Rs.), rating, preparation time and stock. You can search by name and filter by category. Open an item to see its description, allergens, reviews and to add it to the cart.

## Availability
An item can be ordered only when the cafeteria has it switched on, it is in stock, and the cafeteria is open. Items are hidden automatically when they sell out and come back when the cafeteria restocks. Cards show "Available", "Low Stock" (fewer than 5 left) or "Sold Out". There is no fixed daily menu schedule: what is available is what the app shows right now.

## Dietary labels
Cafeterias mark items with dietary labels: Vegetarian, Vegan, Halal, No beef, No pork, Nut free, Dairy free, Gluten free and Egg free. A label means the item meets it. Customers can save the labels they need on their Profile page; checkout then warns if a cart item does not meet them.

## Spice level
Items do not have a fixed spice rating. When you order, you choose mild, medium or hot for each item. Some descriptions mention chilli or spicy ingredients.

## Allergens
Each item can list allergens in its description area. If you have an allergy, check the allergens and ask the cafeteria in person; J-Eats cannot guarantee there are no traces.

## Nutrition
J-Eats has no nutrition data (calories, protein, carbohydrates) for menu items.

## Reviews and ratings
After an order is delivered or collected, customers can rate each meal and write a review, and rate the delivery and the cafeteria's cleanliness. Ratings show on the item and cafeteria.

## Favourites
Customers can mark items as favourites with the heart on the food page.
