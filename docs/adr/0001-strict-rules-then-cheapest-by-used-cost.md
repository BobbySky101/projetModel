# Strict rules, then the cheapest plan by Used cost

The planner filters recipes with strict rules (time limit, Repeat window, one Main-ingredient tag per week, budget), then picks the cheapest set of Dinners by **Used cost**: the quantity each Ingredient uses × its Food price, with Staples at zero. We chose this over a weighted score because a score needs weights we have no basis to tune, and "cheapest that follows the rules" can be explained in one line per Dinner. We chose Used cost over Checkout cost (whole packages) because Checkout cost needs package sizes and a value for leftovers. Checkout cost is still shown with the shopping list. (Decided 2026-12-14.)

## Considered Options

- **Weighted score (cost and variety):** rejected; the weights can't be tuned.
- **Checkout cost:** more accurate and rewards Dinners that share Products, but too much modelling for a first version. Revisit once the plan is in real use.

## Consequences

- A Dinner with an Unpriced non-Staple Ingredient ranks after every fully priced Dinner, so missing prices never make a Dinner look cheap.
- When nothing fits the budget, the cheapest plan is still shown, marked as over budget.
