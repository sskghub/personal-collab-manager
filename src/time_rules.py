def is_off_hours(received_hour: int) -> bool:
    """Return True for 10 PM through 5:59 AM."""
    if not isinstance(received_hour, int):
        raise TypeError("received_hour must be an integer from 0 to 23")
    if received_hour < 0 or received_hour > 23:
        raise ValueError("received_hour must be between 0 and 23")
    return received_hour >= 22 or received_hour < 6
