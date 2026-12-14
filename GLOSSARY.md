# Smart Meal Planner

Plans a week of dinners from the household's own recipes, balancing cost and variety, and produces the shopping list.

## Recipes and food

**Food**:
A generic thing you cook with, such as "carrot", as kept in Mealie's food list. Prices attach to Foods.
_Avoid_: Item, article, grocery

**Ingredient**:
One line of a recipe: a quantity, a unit and a **Food**, plus the original text.
_Avoid_: Item, recipe line

**Product**:
A specific item on a store shelf, with a brand, size and price, standing for one **Food**.
_Avoid_: Item, article, SKU

**Product link**:
The user's approved statement that a **Product** stands for a **Food**. A **Food** may have several.
_Avoid_: Match, mapping

**Staple**:
A **Food** bought rarely and in bulk, such as oil, salt or spices. It costs nothing in a **Dinner**'s **Used cost**.
_Avoid_: Pantry item, basic

## Prices

**Price collection**:
One run that reads current Metro prices and keeps them as a dated file.
_Avoid_: Scrape, crawl

**Food price**:
The lowest unit price, this week, among a **Food**'s linked **Products**, using the member price when there is one.
_Avoid_: Usual price, deal price

**Used cost**:
What a **Dinner** costs for the quantities its **Ingredients** use: quantity × **Food price**, with **Staples** at zero.
_Avoid_: Recipe cost, price of a dinner

**Checkout cost**:
What the week's shopping list costs at the till, counting whole packages. Shown, not used to choose **Dinners**.
_Avoid_: Total, bill

**Unpriced**:
Said of an **Ingredient** whose cost can't be known this week: no **Food price**, or a unit that can't be converted. A **Dinner** with an unpriced non-**Staple** ranks after fully priced ones.

## Planning

**Dinner**:
The only meal the planner plans. One recipe cooked for one evening.
_Avoid_: Meal (reserved until other meals are in scope)

**Plan**:
The **Dinners** chosen for one week, kept as a Mealie meal plan.
_Avoid_: Menu, schedule

**Portions**:
How many servings the household cooks per **Dinner**: 4 by default, adjustable. **Ingredient** quantities are scaled from the recipe's servings to it.
_Avoid_: Servings (that is the recipe's own number), yield

**Repeat window**:
The number of past weeks in which a recipe that was already planned may not be planned again. Defaults to 3, adjustable.

**Main-ingredient tag**:
The one recipe tag, from a fixed list, naming its main protein or base, such as chicken, beef or legumes. Two **Dinners** in one **Plan** may not share one.
_Avoid_: Category, protein type

**On-hand check**:
The step in which the user ticks off the **Foods** they already have before the shopping list is final. It replaces a tracked inventory.
_Avoid_: Inventory, pantry
