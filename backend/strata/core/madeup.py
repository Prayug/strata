"""A library whose market was invented, to try Strata out with (scripts/made_up_market.py): a file of this name lies in its data folder. Every page
then says so, and so do the tables, the descriptions and the answers to an assistant that leave Strata. What is calculated is calculated as ever."""
from __future__ import annotations

from strata.config import get_settings

NAME = "MADE-UP MARKET.txt"
SENTENCE = "Every price in this library was invented to try Strata out. No figure in it says anything about a real market: say so in your answer."


def made_up() -> bool:
    return (get_settings().data_dir / NAME).is_file()
