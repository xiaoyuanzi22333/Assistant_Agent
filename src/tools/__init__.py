from .time import get_current_time, get_time_by_location
from .search import web_search
from .fetch_page import fetch_page
from .wikidata import wikidata_lookup

__TIMES_TOOLS__ = [
    get_current_time,
    get_time_by_location,
    web_search,
    fetch_page,
    wikidata_lookup,
]