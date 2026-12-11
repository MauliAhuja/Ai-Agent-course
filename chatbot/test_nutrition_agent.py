import unittest

from chatbot.nutrition_agent import (
    Ingredient,
    _calculate_ingredients,
    _search_foods,
    nutrition_agent,
)


class NutritionAgentTests(unittest.TestCase):
    def test_calculates_from_csv_per_100_gram_values(self) -> None:
        result = _calculate_ingredients([Ingredient(food_item="Banana", grams=150)])

        self.assertIn("133.5 cal", result)
        self.assertIn("Total: 133.5 cal", result)

    def test_conflicting_food_entries_are_not_guessed(self) -> None:
        result = _calculate_ingredients(
            [Ingredient(food_item="Chicken Breast", grams=100)]
        )

        self.assertIn("multiple database entries", result)
        self.assertNotIn("Total:", result)

    def test_category_resolves_conflicting_entry(self) -> None:
        result = _calculate_ingredients(
            [
                Ingredient(
                    food_item="Chicken Breast",
                    food_category="Poultry&Fowl",
                    grams=100,
                )
            ]
        )

        self.assertIn("172.0 cal", result)
        self.assertIn("Total: 172.0 cal", result)

    def test_unknown_food_does_not_produce_a_calorie_total(self) -> None:
        result = _calculate_ingredients(
            [Ingredient(food_item="Food Not In Dataset", grams=100)]
        )

        self.assertIn("No exact database match", result)
        self.assertNotIn("Total:", result)

    def test_search_returns_dataset_matches(self) -> None:
        result = _search_foods("banana")

        self.assertIn("Banana", result)
        self.assertIn("89 cal", result)

    def test_agent_has_price_checker_for_price_lookups(self) -> None:
        self.assertTrue(
            any(tool.name == "food-price-checker" for tool in nutrition_agent.tools)
        )


if __name__ == "__main__":
    unittest.main()
