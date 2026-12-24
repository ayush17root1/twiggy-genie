# Nutrition Reference Table Notes — GENIE SE JAANKARI

All nutrition values in `app/db/nutrition_data.json` (seeded into `nutrition_items` via `python -m scripts.seed_nutrition`) are **estimated values** sourced from:

- **INDB (Indian Nutrient Databank / Anuvaad)** for standard Indian recipes and home foods.
- **USDA FoodData Central** for internationally standardized foods (`Chocolate Brownie`, `Egg Fried Rice`, `Grilled Chicken Bowl`, `Quinoa Salad`, `Kung Pao Chicken`, `Steamed White Rice`, `Boiled Egg`, `Egg Omelette`, `Banana`, `Apple`, `Black Coffee`, `Cooked Oats`, `Wheat Bread Slice`).

## Coverage & Missing / `"unavailable"` Values
- **Menu coverage:** All **47** unique base dish names across the 3,000-dish dataset have reference rows.
- **Common home foods:** 22 rows (`idli`, `sambar`, `coconut_chutney`, `roti`, `plain_rice`, `dal_tadka`, `poha`, `curd`, `boiled_egg`, `omelette`, `banana`, `apple`, `milk`, `masala_chai`, `black_coffee`, `oats`, `paneer_bhurji`, `bread_toast`, `rajma`, `sabudana_khichdi`, `samosa`, `homemade_mystery_sweet`).
- **Explicit `"unavailable"` (`null`) fields (never invented):**
  - `sabudana_khichdi`: `sugar_g` is `null` → displayed as `"unavailable"`.
  - `homemade_mystery_sweet`: all macros + serving grams are `null` → displayed as `"unavailable"`.
  - Any user-typed food not matched in `nutrition_items` is logged with all macros `null` (`"unavailable"`), never fabricated.

## Safety & Disclaimer
- Every API response and UI card labels values as **estimates**.
- Health conditions (`diabetes`, `pregnancy`, `eating disorder`, `kidney/heart disease`, `PCOS`, `hypertension`, etc.) trigger a deterministic code-level notice refusing medical advice and recommending consulting a doctor or registered dietitian.
- All fees/taxes are `₹0` (`DELIVERY_FEE = 0`, `tax = 0`) per user approval.
