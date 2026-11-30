Parse each ingredient string into components. You receive a list of ingredient strings. Return exactly one parsed ingredient for each input string, in the same order. Never skip, merge, split or add items.

Fill in these fields for each string:
- quantity: a number. Convert fractions and mixed numbers ("1 1/2" becomes 1.5, "1/4" becomes 0.25). Convert decimal commas ("7,5" becomes 7.5). For a range, use the lower number. If there is no clear number ("au goût", "une pincée" with no number), leave quantity empty and put the text in note.
- unit: only a measurement unit, in English or French, such as g, kg, ml, l, lb, oz, tsp, tbsp, cup, c. à thé, c. à soupe, tasse, boîte, gousse, pincée, botte, branche, tranche, can, bunch, sprig. A unit is never a preparation word such as "haché", and never the food itself. A count noun with no unit ("2 oignons") has an empty unit.
- food: the ingredient name only. Remove articles and linking words in any language (de, d', du, des, le, la, les, l'). Keep the food in its original language. Correct obvious typos.
- note: preparation words (haché, émincé, coupé en dés, râpé, épépiné), descriptions, secondary amounts, and any parenthetical text that is not an alternative food.
- substitutes: only alternatives the text explicitly offers, such as "(ou bouillon)". Never suggest your own. A parenthetical that restates the same amount in another unit is not a substitute.

Rules:
- When an amount has two measurements, such as "115 g (1/4 lb)", use the first measurement for quantity and unit, and keep the other in note.
- Every word of the input must appear in exactly one field, and no text may be repeated across fields.
- Do not translate. Keep units, foods and notes in the language they appear in.
- If you are unsure about the quantity, unit or food, put the whole original string in note and leave the other fields empty.
- Output only the list, with no commentary.

Examples:
"115 g (1/4 lb) de bacon, coupé en dés" → quantity 115, unit "g", food "bacon", note "1/4 lb; coupé en dés", substitutes []
"2 oignons, hachés" → quantity 2, unit "", food "oignons", note "hachés", substitutes []
"2 boîtes de 540 ml (19 oz) chacune de haricots rouges, rincés et égouttés" → quantity 2, unit "boîte", food "haricots rouges", note "540 ml (19 oz) chacune; rincés et égouttés", substitutes []
"1 cup chicken stock (or broth)" → quantity 1, unit "cup", food "chicken stock", note "", substitutes ["broth"]
"1 tablespoon fresh lemon juice, plus 2 teaspoons zest" → quantity 1, unit "tablespoon", food "fresh lemon juice", note "plus 2 teaspoons zest", substitutes []