import csv
import difflib
import os
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

import dotenv
from agents import Agent, function_tool
from agents.mcp import MCPServerStreamableHttp
from pydantic import BaseModel, Field


DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "calories.csv"
REQUIRED_COLUMNS = {
    "FoodCategory",
    "FoodItem",
    "Cals_per100grams",
    "KJ_per100grams",
}

dotenv.load_dotenv()


@dataclass(frozen=True)
class Food:
    name: str
    category: str
    calories_per_100g: float
    kilojoules_per_100g: float


class Ingredient(BaseModel):
    food_item: str = Field(min_length=1, max_length=100)
    grams: float = Field(default=100, gt=0, le=5000)
    food_category: str | None = None


def _parse_energy(value: str, unit: str) -> float:
    return float(value.strip().removesuffix(unit).strip().replace(",", ""))


def _load_foods(path: Path = DATA_PATH) -> list[Food]:
    foods = []
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None or not REQUIRED_COLUMNS.issubset(reader.fieldnames):
            raise ValueError(f"{path} is missing required calorie data columns")

        for line_number, row in enumerate(reader, start=2):
            try:
                food = Food(
                    name=row["FoodItem"].strip(),
                    category=row["FoodCategory"].strip(),
                    calories_per_100g=_parse_energy(row["Cals_per100grams"], "cal"),
                    kilojoules_per_100g=_parse_energy(row["KJ_per100grams"], "kJ"),
                )
            except (AttributeError, TypeError, ValueError) as error:
                raise ValueError(
                    f"Invalid calorie data in {path} at line {line_number}"
                ) from error
            if not food.name or not food.category:
                raise ValueError(f"Missing food name or category at line {line_number}")
            foods.append(food)

    if not foods:
        raise ValueError(f"No calorie data found in {path}")
    return foods


def _normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


FOODS = _load_foods()
FOODS_BY_NAME: dict[str, list[Food]] = defaultdict(list)
for food in FOODS:
    FOODS_BY_NAME[_normalize(food.name)].append(food)


def _format_food(food: Food) -> str:
    return (
        f"{food.name} ({food.category}): "
        f"{food.calories_per_100g:g} cal and "
        f"{food.kilojoules_per_100g:g} kJ per 100 g"
    )


def _search_foods(query: str) -> str:
    normalized_query = _normalize(query)
    if not normalized_query:
        return "Enter a food name to search the calorie database."

    exact_matches = FOODS_BY_NAME.get(normalized_query, [])
    if exact_matches:
        return "Database matches:\n" + "\n".join(
            f"- {_format_food(food)}" for food in exact_matches
        )

    names = list(FOODS_BY_NAME)
    candidates = difflib.get_close_matches(
        normalized_query, names, n=5, cutoff=0.45
    )
    if not candidates:
        return f"No close food matches found for '{query}'."

    return "Closest database matches (confirm the item before calculating):\n" + "\n".join(
        f"- {_format_food(food)}"
        for candidate in candidates
        for food in FOODS_BY_NAME[candidate]
    )


def _resolve_food(ingredient: Ingredient) -> Food | str:
    matches = FOODS_BY_NAME.get(_normalize(ingredient.food_item), [])
    if ingredient.food_category:
        category = _normalize(ingredient.food_category)
        matches = [food for food in matches if _normalize(food.category) == category]

    if not matches:
        return (
            f"No exact database match for '{ingredient.food_item}'. "
            "Search for a matching food name and use its exact database entry."
        )

    profiles = {
        (food.calories_per_100g, food.kilojoules_per_100g): food for food in matches
    }
    if len(profiles) > 1:
        options = ", ".join(
            f"{food.category}: {food.calories_per_100g:g} cal/100 g"
            for food in profiles.values()
        )
        return (
            f"'{ingredient.food_item}' has multiple database entries ({options}). "
            "Ask the user which category they mean."
        )
    return next(iter(profiles.values()))


def _calculate_ingredients(ingredients: list[Ingredient]) -> str:
    if not ingredients:
        return "Add at least one food item to calculate a meal."
    if len(ingredients) > 30:
        return "A single calculation can include at most 30 ingredients."

    resolved: list[tuple[Ingredient, Food]] = []
    errors = []
    for ingredient in ingredients:
        food = _resolve_food(ingredient)
        if isinstance(food, str):
            errors.append(f"- {food}")
        else:
            resolved.append((ingredient, food))

    if errors:
        return "I couldn't safely calculate the full meal:\n" + "\n".join(errors)

    lines = []
    total_calories = 0.0
    total_kilojoules = 0.0
    for ingredient, food in resolved:
        factor = ingredient.grams / 100
        calories = food.calories_per_100g * factor
        kilojoules = food.kilojoules_per_100g * factor
        total_calories += calories
        total_kilojoules += kilojoules
        lines.append(
            f"- {food.name} ({food.category}), {ingredient.grams:g} g: "
            f"{calories:.1f} cal, {kilojoules:.1f} kJ"
        )

    lines.append(f"Total: {total_calories:.1f} cal, {total_kilojoules:.1f} kJ")
    lines.append("Values are calculated from the project calorie database per 100 g.")
    return "\n".join(lines)


@function_tool
def search_foods(query: str) -> str:
    """Search the project's calorie database for exact or similar food names."""
    return _search_foods(query)


@function_tool
def calculate_meal_calories(ingredients: list[Ingredient]) -> str:
    """Calculate calories and kJ for foods and gram quantities from the CSV database."""
    return _calculate_ingredients(ingredients)


exa_api_key = os.getenv("EXA_API_KEY", "").strip()
exa_search_mcp: MCPServerStreamableHttp | None = None
if exa_api_key:
    exa_search_mcp = MCPServerStreamableHttp(
        name="Exa Search MCP",
        params={
            "url": f"https://mcp.exa.ai/mcp?{urlencode({'exaApiKey': exa_api_key})}",
            "timeout": 90,
        },
        client_session_timeout_seconds=90,
        cache_tools_list=True,
        max_retry_attempts=1,
    )

    price_checker_agent = Agent(
        name="Food Price Checker",
        model=os.getenv("OPENAI_DEFAULT_MODEL", "gpt-4.1-mini"),
        instructions="""
Find approximate current grocery prices for the foods and location in the
request. Use Exa web search for current retailer or grocery sources. Include
the store, price, currency, package size, and a markdown link for each result.
Label results as estimates, and do not invent prices when reliable results
are unavailable. If the location is missing, ask for it.
""",
        mcp_servers=[exa_search_mcp],
    )
    price_checker_tool = price_checker_agent.as_tool(
        tool_name="food-price-checker",
        tool_description="Search the web for approximate prices of foods in a specified location.",
    )
else:

    @function_tool(name_override="food-price-checker")
    def price_checker_tool(query: str) -> str:
        """Report that online price search needs an Exa API key."""
        return "Online price lookup is not configured. Set EXA_API_KEY to enable it."


nutrition_agent = Agent(
    name="Nutrition Assistant",
    model=os.getenv("OPENAI_DEFAULT_MODEL", "gpt-4.1-mini"),
    instructions="""
You answer questions about food nutrition, calories, and meal ideas.
Use only the project's calorie database for numeric calorie or energy values.
For calorie questions, search the database when needed and use
calculate_meal_calories with the food names and gram amounts. If no amount is
given, use 100 g and clearly say that this is the reference serving. Do not
convert counts, cups, or spoons to grams unless the user supplies a weight.
If a food has conflicting database entries, ask which category they mean.
If an exact item is missing, say so instead of inventing a value. The database
contains calories and kJ per 100 g; it does not provide complete nutrients,
recipes, prices, or medical advice.
When the user asks for food prices or a meal plan with prices, use the
food-price-checker tool to find current approximate prices. If the user has not
given a country or city, ask for their location before searching because prices
vary by location. Do not invent prices or claim the calorie database contains
price information. If the tool says price search is not configured, explain
that EXA_API_KEY must be configured before online prices are available.
Keep answers clear and concise. For meal suggestions, distinguish general
ideas from values verified by the database.
""",
    tools=[
        search_foods,
        calculate_meal_calories,
        price_checker_tool,
    ],
)
