import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from langchain_core.tools import tool


@tool
def get_current_time() -> str:
    """Get the current time. Use this whenever the user asks about 'today', 'now', or current events."""
    print("get_current_time called")
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

@tool
def get_time_by_location(location: str) -> str:
    """Get the current time in a given IANA timezone (e.g. 'Asia/Shanghai'). Use this when the user asks about a specific time zone or event."""
    print("get_time_by_location called")
    tz_name = (location or "").strip()
    if not tz_name:
        return "Error: location must be an IANA timezone like 'Asia/Shanghai'."

    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return f"Error: unknown timezone '{tz_name}'. Use an IANA timezone like 'Asia/Shanghai'."

    now = datetime.datetime.now(tz)
    return now.strftime("%Y-%m-%d %H:%M:%S %Z (UTC%z)")


if __name__ == "__main__":
    print(get_current_time.invoke({}))
    print(get_time_by_location.invoke({"location": "Asia/Shanghai"}))